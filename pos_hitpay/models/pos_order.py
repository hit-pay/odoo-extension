# -*- coding: utf-8 -*-
from odoo import _, api, models
from odoo.exceptions import UserError

from .hitpaypos_client import HitpayPosClient


class PosOrder(models.Model):
    _inherit = "pos.order"

    @api.model
    def refund_payment(self, data):
        line = self.env["pos.order.line"].browse(int(data.get("order_line_id", 0))).exists()
        method = self.env["pos.payment.method"]._hitpay_method(data.get("payment_method_id"))
        if not line or not line.order_id:
            raise UserError(_("The original POS order line could not be found."))
        payment = line.order_id.payment_ids.filtered(
            lambda payment: payment.payment_method_id.payment_provider == "hitpay" and payment.hitpay_payment_id
        )[:1]
        if not payment:
            raise UserError(_("HitPay payment ID not found for this order."))
        if payment.payment_method_id != method:
            raise UserError(_("The original payment was not made with this HitPay payment method."))
        payload = {"payment_id": payment.hitpay_payment_id, "amount": abs(float(data.get("amount", 0)))}
        result = HitpayPosClient().refundPayment(method, payload)
        if result.get("message"):
            return {"status": "error", "message": result["message"]}
        values = {
            "hitpay_refund_id": result.get("id"),
            "hitpay_refund_amount": result.get("amount_refunded"),
            "hitpay_refund_currency": result.get("currency"),
        }
        payment.write(values)
        return {"status": "success", "response": values}
