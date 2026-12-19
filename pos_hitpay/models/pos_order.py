# -*- coding: utf-8 -*-
import math
from datetime import timedelta
from uuid import UUID

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .hitpaypos_client import HitpayPosClient


class HitpayPosRefund(models.Model):
    _name = "pos.hitpay.refund"
    _description = "HitPay POS Refund Attempt"
    _order = "id desc"

    payment_id = fields.Many2one("pos.payment", required=True, ondelete="restrict", index=True)
    request_uuid = fields.Char(required=True)
    amount = fields.Monetary(required=True, currency_field="currency_id")
    currency_id = fields.Many2one(related="payment_id.currency_id", store=True)
    status = fields.Selection(
        [("pending", "Pending"), ("succeeded", "Succeeded"), ("failed", "Failed")],
        required=True,
        default="pending",
        index=True,
    )
    response = fields.Json()

    _unique_request_uuid = models.Constraint(
        "unique (request_uuid)", "A HitPay refund request with this UUID already exists."
    )


class PosOrder(models.Model):
    _inherit = "pos.order"

    @api.model
    def refund_payment(self, data):
        line = self.env["pos.order.line"].browse(int(data.get("order_line_id", 0))).exists()
        if not line or not line.order_id:
            raise UserError(_("The original POS order line could not be found."))
        try:
            config_id = int(data.get("pos_config_id", 0))
        except (TypeError, ValueError):
            config_id = 0
        if config_id != line.order_id.config_id.id:
            raise UserError(_("The refund order does not belong to this Point of Sale."))
        method = self.env["pos.payment.method"]._hitpay_method(
            data.get("payment_method_id"), config_id
        )
        try:
            original_payment_id = int(data.get("original_payment_id", 0))
        except (TypeError, ValueError):
            original_payment_id = 0
        payment = line.order_id.payment_ids.filtered(
            lambda payment: payment.id == original_payment_id
            and payment.payment_method_id.payment_provider == "hitpay"
            and payment.hitpay_payment_id
        )[:1]
        if not payment:
            raise UserError(_("HitPay payment ID not found for this order."))
        if payment.payment_method_id != method:
            raise UserError(_("The original payment was not made with this HitPay payment method."))

        try:
            amount = abs(float(data.get("amount", 0)))
            request_uuid = str(UUID(data.get("request_uuid", "")))
        except (TypeError, ValueError, AttributeError):
            raise UserError(_("The refund amount or request identifier is invalid."))
        currency = payment.currency_id
        amount = currency.round(amount) if math.isfinite(amount) else amount
        if not math.isfinite(amount) or currency.compare_amounts(amount, 0) <= 0:
            raise UserError(_("Refund amount must be greater than zero."))

        Refund = self.env["pos.hitpay.refund"].sudo()
        # Serialize refunds for this payment so concurrent RPC calls cannot
        # both pass the remaining-balance check.
        self.env.cr.execute("SELECT id FROM pos_payment WHERE id = %s FOR UPDATE", [payment.id])
        refund = Refund.search([("request_uuid", "=", request_uuid)], limit=1)
        if refund:
            if refund.payment_id != payment or currency.compare_amounts(refund.amount, amount):
                raise UserError(_("This refund request identifier was already used for another refund."))
            if refund.status == "succeeded":
                return {"status": "success", "response": refund.response}
            if refund.status == "failed":
                return {"status": "error", "message": _("This refund request failed. Start a new refund attempt.")}
            if refund.create_date < fields.Datetime.now() - timedelta(hours=23):
                return {
                    "status": "pending",
                    "message": _("This refund is still unconfirmed. Reconcile it with HitPay before retrying."),
                }
        else:
            refunded = sum(Refund.search([
                ("payment_id", "=", payment.id),
                ("status", "in", ["pending", "succeeded"]),
            ]).mapped("amount"))
            remaining = abs(payment.amount) - refunded
            if currency.compare_amounts(amount, remaining) > 0:
                raise UserError(_("Refund amount exceeds the remaining refundable balance (%s).") % currency.round(remaining))
            refund = Refund.create({
                "payment_id": payment.id,
                "request_uuid": request_uuid,
                "amount": amount,
                "status": "pending",
            })

        try:
            result = HitpayPosClient().refundPayment(
                method,
                {"payment_id": payment.hitpay_payment_id, "amount": amount},
                idempotency_key=request_uuid,
            )
        except UserError as error:
            # The gateway may have accepted a request whose response timed out.
            # Keep its amount reserved and let a retry reuse the same key.
            return {"status": "pending", "message": str(error)}

        if result.get("_http_status", 200) >= 400:
            refund.status = "failed" if result["_http_status"] < 500 else "pending"
            return {
                "status": "error" if refund.status == "failed" else "pending",
                "message": result.get("message") or _("HitPay could not confirm the refund result."),
            }

        try:
            returned_amount = float(result.get("amount_refunded"))
        except (TypeError, ValueError):
            returned_amount = None
        if (
            not result.get("id")
            or result.get("status") != "succeeded"
            or result.get("payment_id") != payment.hitpay_payment_id
            or returned_amount is None
            or currency.compare_amounts(returned_amount, amount)
        ):
            # Keep the reservation: the gateway response is ambiguous and must
            # be reconciled before another refund can use this balance.
            return {"status": "pending", "message": _("HitPay returned an unconfirmed refund result. Retry this request to reconcile it.")}

        values = {
            "hitpay_refund_id": result["id"],
            "hitpay_refund_amount": returned_amount,
            "hitpay_refund_currency": result.get("currency"),
        }
        refund.write({"status": "succeeded", "response": values})
        payment.write(values)
        return {"status": "success", "response": values}
