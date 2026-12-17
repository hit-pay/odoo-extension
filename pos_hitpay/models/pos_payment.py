# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from urllib.parse import urljoin
import requests
from requests.exceptions import ReadTimeout
from odoo.exceptions import UserError
import logging
import json

_logger = logging.getLogger(__name__)


class PosPayment(models.Model):
    _inherit = 'pos.payment'

    hitpay_payment_status = fields.Char('Hitpay Payment Status')
    hitpay_payment_id = fields.Char('Hitpay Payment ID')
    hitpay_payment_request_id = fields.Char('Hitpay Payment Request ID')
    hitpay_payment_amount = fields.Char('Hitpay Payment Amount')
    hitpay_payment_currency = fields.Char('Hitpay Payment Currency')
    hitpay_payment_reference = fields.Char('Hitpay Payment Reference')
    hitpay_refund_id = fields.Char('Hitpay Payment Refund ID')
    hitpay_refund_amount = fields.Char('Hitpay Payment Refund Amount')
    hitpay_refund_currency = fields.Char('Hitpay Payment Refund Currency')
    
    @api.model
    def _load_pos_data_fields(self, config):
        # Once fields are explicitly listed, Odoo only exposes relations for
        # those fields to the frontend model. Keep the core relations and
        # values used to create and display a payment line in this list.
        return super()._load_pos_data_fields(config) + [
            'id', 'uuid', 'pos_order_id', 'amount', 'amount_currency',
            'currency_id', 'foreign_currency_id', 'currency_rate',
            'payment_method_id', 'payment_date', 'partner_id', 'session_id',
            'user_id', 'company_id', 'card_type', 'card_brand', 'card_no',
            'cardholder_name', 'payment_method_authcode',
            'payment_method_issuer_bank', 'payment_method_payment_mode',
            'transaction_id', 'payment_status', 'ticket', 'is_change',
            'account_move_id', 'qr_code',
            'hitpay_payment_status', 'hitpay_payment_id', 'hitpay_payment_request_id',
            'hitpay_payment_amount', 'hitpay_payment_currency', 'hitpay_payment_reference',
            'hitpay_refund_id', 'hitpay_refund_amount', 'hitpay_refund_currency',
        ]
       
