# coding: utf-8
import logging
from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

class PosHitpayController(http.Controller):
    _notification_url = '/pos/hitpay/webhook'

    @http.route(_notification_url, type='http', methods=['GET', 'POST'], auth='public', csrf=False)
    def notification(self):
        # HitPay's redirect and webhook both return here. Payment completion is
        # confirmed by the authenticated server-side status lookup from the POS.
        return request.make_response('OK', headers=[('Content-Type', 'text/plain')])
