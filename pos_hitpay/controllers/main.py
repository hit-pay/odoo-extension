# -*- coding: utf-8 -*-
import hashlib
import hmac
import logging

from werkzeug.exceptions import Forbidden

from odoo import http
from odoo.http import request

from ..constants import POS_HITPAY_NOTIFICATION_URL
from ..models.hitpaypos_client import HitpayPosClient

_logger = logging.getLogger(__name__)


class PosHitpayController(http.Controller):
    _notification_url = POS_HITPAY_NOTIFICATION_URL

    @http.route(_notification_url, type="http", methods=["GET", "POST"], auth="public", csrf=False)
    def notification(self):
        if request.httprequest.method == "GET":
            # A browser redirect is not proof of payment.
            return request.make_response("Payment status is handled by the POS.", headers=[("Content-Type", "text/plain")])

        data = request.httprequest.values.to_dict(flat=True)
        payment_request_id = data.get("payment_request_id")
        if not payment_request_id:
            return request.make_response("Ok", headers=[("Content-Type", "text/plain")])

        payment_request = request.env["pos.hitpay.request"].sudo().search([
            ("payment_request_id", "=", payment_request_id),
        ], limit=1)
        if not payment_request:
            _logger.warning("HitPay callback for unknown payment request %s", payment_request_id)
            # The callback can arrive before request_payment commits the row
            # created after the HitPay API call. Ask HitPay to retry instead
            # of acknowledging and losing this notification.
            return request.make_response("Retry", status=503, headers=[("Content-Type", "text/plain")])

        self._verify_notification_signature(data, payment_request)
        if payment_request.status == "completed":
            return request.make_response("Ok", headers=[("Content-Type", "text/plain")])

        try:
            callback_amount = float(data.get("amount", 0))
        except (TypeError, ValueError):
            callback_amount = 0
        currency = payment_request.currency_id
        if (
            data.get("status") != "completed"
            or data.get("reference_number") != payment_request.reference
            or currency.compare_amounts(callback_amount, payment_request.amount)
            or (data.get("currency") or "").upper() != currency.name.upper()
        ):
            _logger.warning("HitPay callback does not match payment request %s", payment_request_id)
            return request.make_response("Ok", headers=[("Content-Type", "text/plain")])

        # Do not trust callback status alone. Re-query HitPay and persist the
        # authoritative response so the POS can recover it after reconnecting.
        invoice = HitpayPosClient().getPaymentStatus(
            payment_request.payment_method_id,
            payment_request.payment_request_id,
        )
        reconciled = not invoice.get("error") and request.env["pos.payment.method"]._reconcile_hitpay_invoice(payment_request, invoice)
        if not reconciled or payment_request.status == "pending":
            _logger.warning("Could not reconcile HitPay payment request %s", payment_request_id)
            return request.make_response("Retry", status=503)

        return request.make_response("Ok", headers=[("Content-Type", "text/plain")])

    @staticmethod
    def _verify_notification_signature(data, payment_request):
        received_signature = data.get("hmac")
        salt = payment_request.payment_method_id.pos_hitpay_api_salt
        if not received_signature or not salt:
            _logger.warning("HitPay callback is missing an HMAC or configured API salt.")
            raise Forbidden()

        signing_string = "".join(
            f"{key}{data[key]}" for key in sorted(data) if key != "hmac"
        )
        expected_signature = hmac.new(
            salt.encode("utf-8"),
            signing_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(
            received_signature.encode("utf-8"), expected_signature.encode("utf-8")
        ):
            _logger.warning("HitPay callback has an invalid HMAC.")
            raise Forbidden()
