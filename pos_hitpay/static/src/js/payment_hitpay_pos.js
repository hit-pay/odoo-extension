import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";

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
            try {
                const result = await this.env.services.orm.silent.call("pos.order", "refund_payment", [{
                    order_line_id: refundedLine.refunded_orderline_id.id,
                    amount: line.amount,
                    payment_method_id: this.payment_method_id.id,
                }]);
                if (result.status !== "success") {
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
            const orderId = order.name.replace(/[ -]/g, "").toUpperCase();
            const response = await this.callPaymentMethod("request_payment", [this.payment_method_id.id, {
                amount: line.amount,
                currency: this.pos.currency.name,
                customer_name: this.pos.company.name,
                customer_email: this.pos.company.email,
                referenceId: orderId,
                payment_method_id: this.payment_method_id.id,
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
        while (this.pos.getOrder()?.uid === orderUid) {
            await new Promise((resolve) => setTimeout(resolve, 5000));
            const result = await this.callPaymentMethod("get_latest_pos_hitpay_status", [this.payment_method_id.id, {
                hitpay_invoice_id: line.uiState.hitpayInvoiceId,
                payment_method_id: this.payment_method_id.id,
            }]);
            const invoice = result?.response;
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
            if (["failed", "canceled", "cancelled"].includes(invoice.status)) {
                line.setPaymentStatus("retry");
                return false;
            }
        }
        return false;
    }

    async sendPaymentCancel(line) {
        const invoiceId = line.uiState.hitpayInvoiceId;
        if (!invoiceId) {
            return true;
        }
        try {
            const result = await this.callPaymentMethod("delete_payment", [this.payment_method_id.id, {
                hitpay_invoice_id: invoiceId,
                payment_method_id: this.payment_method_id.id,
            }]);
            if (!result?.response?.success && !result?.response?.id) {
                this._showError(result?.response?.message || _t("Could not cancel the HitPay payment."));
                return false;
            }
            line.uiState.hitpayInvoiceId = null;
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
