# -*- coding: utf-8 -*-
import json
import logging

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .hitpaypos_client import HitpayPosClient

_logger = logging.getLogger(__name__)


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
            if method.pos_hitpay_terminal_identifier:
                duplicate = self.search([
                    ("id", "!=", method.id),
                    ("pos_hitpay_terminal_identifier", "=", method.pos_hitpay_terminal_identifier),
                    ("payment_provider", "=", "hitpay"),
                ], limit=1)
                if duplicate:
                    raise ValidationError(_("Terminal %s is already used on payment method %s.") % (method.pos_hitpay_terminal_identifier, duplicate.display_name))

    def _is_write_forbidden(self, fields):
        return super()._is_write_forbidden(fields - {"pos_hitpay_latest_response"})

    @api.model
    def _hitpay_method(self, payment_method_id):
        method = self.sudo().browse(int(payment_method_id)).exists()
        if not method or method.payment_provider != "hitpay" or method.payment_method_type != "terminal":
            raise UserError(_("The selected payment method is not configured for HitPay."))
        if not method.pos_hitpay_api_key:
            raise UserError(_("Configure the HitPay API key on the payment method."))
        if not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(_("You are not allowed to process POS payments."))
        return method

    @api.model
    def request_payment(self, payment_method_id, data):
        method = self._hitpay_method(payment_method_id)
        return HitpayPosClient().createPaymentRequest(method, json.loads(json.dumps(data)))

    @api.model
    def get_latest_pos_hitpay_status(self, payment_method_id, data):
        method = self._hitpay_method(payment_method_id)
        invoice = HitpayPosClient().getPaymentStatus(method, data["hitpay_invoice_id"])
        return {"response": invoice}

    @api.model
    def delete_payment(self, payment_method_id, data):
        method = self._hitpay_method(payment_method_id)
        reader = {"success": True}
        if method.pos_hitpay_terminal_identifier:
            reader = HitpayPosClient().cancelReader(method)
            if not reader.get("success"):
                return {"response": reader, "reader": reader}
        invoice = HitpayPosClient().deletePaymentRequest(method, data["hitpay_invoice_id"])
        return {"response": invoice, "reader": reader}
