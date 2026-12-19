import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { registry } from "@web/core/registry";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";

function createRequestUuid() {
    const cryptoApi = globalThis.crypto;
    if (typeof cryptoApi?.randomUUID === "function") {
        return cryptoApi.randomUUID();
    }

    const bytes = new Uint8Array(16);
    if (typeof cryptoApi?.getRandomValues === "function") {
        cryptoApi.getRandomValues(bytes);
    } else {
        for (let index = 0; index < bytes.length; index++) {
            bytes[index] = Math.floor(Math.random() * 256);
        }
    }
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export class PaymentPosHitpay extends PaymentInterface {
    async sendPaymentRequest(line) {
        const order = this.pos.getOrder();
        if (order.isRefund) {
            line.setPaymentStatus("waiting");
            const refundedLine = order.lines.find((orderLine) => orderLine.refunded_orderline_id);
            if (!refundedLine) {
                this._showError(_t("Could not find the original order line for this refund."));
                line.setPaymentStatus("retry");
                return false;
            }
            const originalOrder = refundedLine.refunded_orderline_id.order_id;
            const originalPayments = (originalOrder?.payment_ids || []).filter(
                (payment) =>
                    payment.payment_method_id?.id === this.payment_method_id.id &&
                    payment.hitpay_payment_id
            );
            if (!originalPayments.length) {
                this._showError(_t("No original HitPay payment was found for this refund."));
                line.setPaymentStatus("retry");
                return false;
            }
            let originalPayment = originalPayments[0];
            if (originalPayments.length > 1) {
                const selectedPaymentId = await makeAwaitable(this.dialog, SelectionPopup, {
                    title: _t("Select the original HitPay payment to refund"),
                    list: originalPayments.map((payment) => ({
                        id: payment.id,
                        label: `${payment.hitpay_payment_reference || payment.hitpay_payment_id} — ${payment.amount}`,
                        item: payment.id,
                    })),
                });
                originalPayment = originalPayments.find((payment) => payment.id === selectedPaymentId);
                if (!originalPayment) {
                    line.setPaymentStatus("retry");
                    return false;
                }
            }
            try {
                const result = await this.env.services.orm.silent.call("pos.order", "refund_payment", [{
                    order_line_id: refundedLine.refunded_orderline_id.id,
                    original_payment_id: originalPayment.id,
                    amount: line.amount,
                    payment_method_id: this.payment_method_id.id,
                    pos_config_id: this.pos.config.id,
                    request_uuid: line.uiState.hitpayRefundRequestId ||= createRequestUuid(),
                }]);
                if (result.status !== "success") {
                    // A confirmed gateway rejection can be retried as a new attempt.
                    // Keep the key for pending results so retries remain idempotent.
                    if (result.status === "error") {
                        line.uiState.hitpayRefundRequestId = null;
                    }
                    throw new Error(result.message || _t("HitPay refund failed."));
                }
                Object.assign(line, result.response);
                line.setPaymentStatus("done");
                return true;
            } catch (error) {
                this._showError(error.message || _t("HitPay refund failed."));
                line.setPaymentStatus("retry");
                return false;
            }
        }

        if (!line.amount || line.amount < 0) {
            this._showError(_t("Cannot process a zero or negative payment amount."));
            line.setPaymentStatus("retry");
            return false;
        }
        line.setPaymentStatus("waiting");
        try {
            line.uiState.hitpayInvoiceId ||= line.hitpay_payment_request_id || null;
            // Reuse a request already created for this payment line. This lets
            // the POS recover a completion recorded by the webhook after a disconnect.
            if (line.uiState.hitpayInvoiceId) {
                return await this._pollPayment(line, order.uid);
            }
            const orderId = order.name.replace(/[ -]/g, "").toUpperCase();
            const response = await this.callPaymentMethod("request_payment", [this.payment_method_id.id, {
                amount: line.amount,
                currency: this.pos.currency.name,
                customer_name: this.pos.company.name,
                customer_email: this.pos.company.email,
                referenceId: orderId,
                payment_method_id: this.payment_method_id.id,
                pos_config_id: this.pos.config.id,
            }]);
            if (!response?.id) {
                throw new Error(response?.message || _t("HitPay did not return a payment request."));
            }
            line.uiState.hitpayInvoiceId = response.id;
            line.hitpay_payment_request_id = response.id;
            line.setPaymentStatus("waiting");
            return await this._pollPayment(line, order.uid);
        } catch (error) {
            this._showError(error.message || _t("Could not connect to HitPay."));
            line.setPaymentStatus("retry");
            return false;
        }
    }

    async _pollPayment(line, orderUid) {
        const maxAttempts = 60;
        for (let attempt = 0; attempt < maxAttempts; attempt++) {
            if (this.pos.getOrder()?.uid !== orderUid) {
                line.setPaymentStatus("retry");
                return false;
            }
            await new Promise((resolve) => setTimeout(resolve, 5000));
            if (this.pos.getOrder()?.uid !== orderUid) {
                line.setPaymentStatus("retry");
                return false;
            }
            try {
                const result = await this.callPaymentMethod("get_latest_pos_hitpay_status", [this.payment_method_id.id, {
                    hitpay_invoice_id: line.uiState.hitpayInvoiceId,
                    payment_method_id: this.payment_method_id.id,
                    pos_config_id: this.pos.config.id,
                }]);
                const invoice = result?.response;
                if (invoice?.error) {
                    throw new Error(invoice.error.message || _t("Could not verify the HitPay payment status."));
                }
                if (!invoice || invoice.id !== line.uiState.hitpayInvoiceId) {
                    continue;
                }
                if (invoice.status === "completed") {
                    line.hitpay_payment_request_id = invoice.id;
                    line.hitpay_payment_reference = invoice.reference_number || "";
                    line.hitpay_payment_status = invoice.status;
                    line.hitpay_payment_amount = invoice.amount;
                    line.hitpay_payment_currency = invoice.currency;
                    line.hitpay_payment_id = invoice.payments?.[0]?.id || "";
                    line.transaction_id = line.hitpay_payment_id || invoice.id;
                    line.setPaymentStatus("done");
                    return true;
                }
                if (["failed", "canceled", "cancelled", "expired"].includes(invoice.status)) {
                    line.uiState.hitpayInvoiceId = null;
                    line.hitpay_payment_request_id = null;
                    line.setPaymentStatus("retry");
                    return false;
                }
            } catch (error) {
                console.warn("HitPay status check failed; retrying the same payment request.", error);
            }
        }
        line.setPaymentStatus("retry");
        return false;
    }

    async sendPaymentCancel(line) {
        const invoiceId = line.uiState.hitpayInvoiceId || line.hitpay_payment_request_id;
        if (!invoiceId) {
            return true;
        }
        line.uiState.hitpayInvoiceId = invoiceId;
        try {
            const result = await this.callPaymentMethod("delete_payment", [this.payment_method_id.id, {
                hitpay_invoice_id: invoiceId,
                payment_method_id: this.payment_method_id.id,
                pos_config_id: this.pos.config.id,
            }]);
            if (!result?.response?.success && !result?.response?.id) {
                this._showError(result?.response?.message || _t("Could not cancel the HitPay payment."));
                return false;
            }
            line.uiState.hitpayInvoiceId = null;
            line.hitpay_payment_request_id = null;
            return true;
        } catch (error) {
            this._showError(error.message || _t("Could not cancel the HitPay payment."));
            return false;
        }
    }

    _showError(message) {
        this.dialog.add(AlertDialog, { title: _t("HitPay POS Error"), body: message });
    }
}

registry.category("pos_payment_providers").add("hitpay", PaymentPosHitpay);
