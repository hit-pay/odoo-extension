# -*- coding: utf-8 -*-
import json
import logging

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .hitpaypos_client import HitpayPosClient

_logger = logging.getLogger(__name__)


class HitpayPosRequest(models.Model):
    _name = "pos.hitpay.request"
    _description = "HitPay POS Payment Request"
    _order = "id desc"

    payment_request_id = fields.Char(required=True, copy=False, index=True)
    payment_method_id = fields.Many2one("pos.payment.method", required=True, ondelete="restrict", index=True)
    config_id = fields.Many2one("pos.config", required=True, ondelete="restrict", index=True)
    session_id = fields.Many2one("pos.session", ondelete="set null", index=True)
    reference = fields.Char(required=True, index=True)
    amount = fields.Monetary(required=True, currency_field="currency_id")
    currency_id = fields.Many2one("res.currency", required=True)
    status = fields.Selection(
        [("pending", "Pending"), ("completed", "Completed"), ("failed", "Failed"),
         ("canceled", "Canceled"), ("expired", "Expired")],
        required=True,
        default="pending",
        index=True,
    )
    payment_id = fields.Char(copy=False, index=True)
    provider_response = fields.Json(copy=False)
    completed_at = fields.Datetime(copy=False)

    _unique_payment_request = models.Constraint(
        "unique (payment_request_id)", "A HitPay payment request can only be recorded once."
    )


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    pos_hitpay_api_key = fields.Char(string="API Key", help="As provided on HitPay dashboard", copy=False, groups="point_of_sale.group_pos_manager")
    pos_hitpay_api_salt = fields.Char(string="API Salt", help="As provided on HitPay dashboard", copy=False, groups="point_of_sale.group_pos_manager")
    pos_hitpay_test_mode = fields.Boolean(string="Test Mode", help="Run transactions in the test environment.")
    pos_hitpay_terminal_identifier = fields.Char(string="Terminal ID", help="[Terminal model]-[Serial number], for example: P400Plus-123456789", copy=False)
    pos_hitpay_latest_response = fields.Char(help="Technical field used to buffer HitPay notifications.", copy=False, groups="base.group_erp_manager")

    @api.model
    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [("hitpay", "HitPay")]

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ["pos_hitpay_test_mode", "pos_hitpay_terminal_identifier"]

    @api.constrains("pos_hitpay_terminal_identifier")
    def _check_pos_hitpay_terminal_identifier(self):
        for method in self:
            if method.pos_hitpay_terminal_identifier and method.pos_hitpay_terminal_identifier.strip():
                terminal_id = method.pos_hitpay_terminal_identifier.strip()
                duplicates = self.search([
                    ("id", "!=", method.id),
                    ("payment_provider", "=", "hitpay"),
                ])
                duplicate = duplicates.filtered(
                    lambda candidate: (candidate.pos_hitpay_terminal_identifier or "").strip()
                    == terminal_id
                )[:1]
                if duplicate:
                    raise ValidationError(_("Terminal %s is already used on payment method %s.") % (terminal_id, duplicate.display_name))

    def _is_write_forbidden(self, fields):
        return super()._is_write_forbidden(fields - {"pos_hitpay_latest_response"})

    @api.model
    def _hitpay_method(self, payment_method_id, pos_config_id):
        if not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(_("You are not allowed to process POS payments."))
        try:
            method_id = int(payment_method_id)
            config_id = int(pos_config_id)
        except (TypeError, ValueError):
            raise UserError(_("The POS payment method or configuration is invalid."))

        # Validate the POS configuration with the caller's normal access rights
        # before sudo is used to read the protected HitPay credentials.
        config = self.env["pos.config"].browse(config_id).exists()
        if not config or config.company_id != self.env.company:
            raise AccessError(_("You cannot use a HitPay method outside the active company."))
        if not config.current_session_id or config.current_session_id.state != "opened":
            raise UserError(_("The selected Point of Sale does not have an open session."))
        if method_id not in config.payment_method_ids.ids:
            raise AccessError(_("The HitPay method is not configured for this Point of Sale."))

        method = self.sudo().browse(method_id).exists()
        if (
            not method
            or method.company_id != config.company_id
            or method.payment_provider != "hitpay"
            or method.payment_method_type != "terminal"
        ):
            raise UserError(_("The selected payment method is not configured for HitPay."))
        if not method.pos_hitpay_api_key:
            raise UserError(_("Configure the HitPay API key on the payment method."))
        return method

    @api.model
    def request_payment(self, payment_method_id, data):
        method = self._hitpay_method(payment_method_id, data.get("pos_config_id"))
        invoice = HitpayPosClient().createPaymentRequest(method, json.loads(json.dumps(data)))
        if invoice.get("id"):
            config = self.env["pos.config"].browse(int(data["pos_config_id"]))
            Request = self.env["pos.hitpay.request"].sudo()
            Request.create({
                "payment_request_id": invoice["id"],
                "payment_method_id": method.id,
                "config_id": config.id,
                "session_id": config.current_session_id.id,
                "reference": data["referenceId"],
                "amount": data["amount"],
                "currency_id": config.currency_id.id,
                "provider_response": invoice,
            })
        return invoice

    @api.model
    def _reconcile_hitpay_invoice(self, payment_request, invoice):
        try:
            returned_amount = float(invoice.get("amount"))
        except (AttributeError, TypeError, ValueError):
            return False
        if (
            not isinstance(invoice, dict)
            or not invoice.get("id")
            or invoice["id"] != payment_request.payment_request_id
            or invoice.get("reference_number") != payment_request.reference
            or payment_request.currency_id.compare_amounts(returned_amount, payment_request.amount)
            or (invoice.get("currency") or "").upper() != payment_request.currency_id.name.upper()
        ):
            return False

        status = invoice.get("status")
        values = {"provider_response": invoice}
        if status == "completed":
            payment_id = (invoice.get("payments") or [{}])[0].get("id")
            if not payment_id:
                return False
            values.update({"status": "completed", "payment_id": payment_id, "completed_at": fields.Datetime.now()})
        elif status in ("failed", "canceled", "cancelled", "expired"):
            values["status"] = "canceled" if status == "cancelled" else status
        payment_request.write(values)
        return True

    @api.model
    def get_latest_pos_hitpay_status(self, payment_method_id, data):
        method = self._hitpay_method(payment_method_id, data.get("pos_config_id"))
        payment_request = self.env["pos.hitpay.request"].sudo().search([
            ("payment_request_id", "=", data["hitpay_invoice_id"]),
            ("payment_method_id", "=", method.id),
            ("config_id", "=", int(data["pos_config_id"])),
        ], limit=1)
        if not payment_request:
            raise UserError(_("HitPay payment request was not found for this POS."))
        if payment_request.status == "completed" and payment_request.provider_response:
            return {"response": payment_request.provider_response}
        invoice = HitpayPosClient().getPaymentStatus(method, payment_request.payment_request_id)
        if self._reconcile_hitpay_invoice(payment_request, invoice):
            invoice = payment_request.provider_response
        return {"response": invoice}

    @api.model
    def delete_payment(self, payment_method_id, data):
        method = self._hitpay_method(payment_method_id, data.get("pos_config_id"))
        payment_request_id = data.get("hitpay_invoice_id")
        payment_request = self.env["pos.hitpay.request"].sudo().search([
            ("payment_request_id", "=", payment_request_id),
            ("payment_method_id", "=", method.id),
            ("config_id", "=", int(data["pos_config_id"])),
        ], limit=1)
        if not payment_request:
            raise UserError(_("HitPay payment request was not found for this POS."))

        if payment_request.status == "completed":
            # A completed charge must not be canceled, and cancelReader targets
            # the terminal rather than a specific payment request.
            return {
                "response": {
                    "success": False,
                    "message": _("A completed HitPay payment cannot be canceled."),
                },
                "reader": {"success": True},
            }

        reader = {"success": True}
        if method.pos_hitpay_terminal_identifier and method.pos_hitpay_terminal_identifier.strip():
            reader = HitpayPosClient().cancelReader(method)
            if not reader.get("success"):
                reader_error = reader.get("error")
                message = (
                    reader.get("message")
                    or (reader_error.get("message") if isinstance(reader_error, dict) else reader_error)
                    or _("Could not cancel the HitPay reader payment.")
                )
                return {
                    "response": {"success": False, "message": message},
                    "reader": reader,
                }
        if payment_request.status != "pending":
            return {"response": {"success": True}, "reader": reader}

        invoice = HitpayPosClient().deletePaymentRequest(method, payment_request.payment_request_id)
        if isinstance(invoice, dict) and invoice.get("success") is True:
            self.env.cr.execute(
                "SELECT id FROM pos_hitpay_request WHERE id = %s FOR UPDATE",
                [payment_request.id],
            )
            payment_request.invalidate_recordset(["status"])
            if payment_request.status == "pending":
                payment_request.write({"status": "canceled"})
            elif payment_request.status == "completed":
                return {
                    "response": {
                        "success": False,
                        "message": _("The HitPay payment completed while cancellation was in progress."),
                    },
                    "reader": reader,
                }
        return {"response": invoice, "reader": reader}
