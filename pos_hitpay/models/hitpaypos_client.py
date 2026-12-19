# -*- coding: utf-8 -*-

import logging
import pprint

import json
import requests
from datetime import datetime
from urllib.parse import quote

from werkzeug import urls

from odoo.http import request
from odoo import models, fields
from ..utils import error_handler
from ..constants import POS_HITPAY_NOTIFICATION_URL
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

class HitpayPosClient():

    errorHandler = error_handler.ErrorHandler()

    def getApiURL(self, payment_method):
        ctx_key = payment_method.pos_hitpay_test_mode
        ctx_value = 'https://api.sandbox.hit-pay.com/v1' if ctx_key else 'https://api.hit-pay.com/v1'

        return ctx_value

    def getDomain(self, payment_method):
        ctx_key = payment_method.pos_hitpay_test_mode
        ctx_value = 'sandbox.hit-pay.com' if ctx_key else 'hit-pay.com'

        return ctx_value
    
    def getApiDomain(self, payment_method):
        ctx_key = payment_method.pos_hitpay_test_mode
        ctx_value = 'sandbox.hit-pay.com' if ctx_key else 'hit-pay.com'

        return ctx_value
    
    def isEmptyString(self, str):
        return not (str and str.strip())
    
    def getCustomerName(self, customer_name):
        customerName = 'NA'
        if customer_name and not self.isEmptyString(customer_name):
            customerName = customer_name
        return customerName
    
    def getCustomerEmail(self, customer_email):
        customerEmail = 'na@notapplicable.com'
        if customer_email and not self.isEmptyString(customer_email):
            customerEmail = customer_email
        return customerEmail

    def createPaymentRequest(self, payment_method, data):
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'X-Requested-With': 'XMLHttpRequest',
            'X-BUSINESS-API-KEY': payment_method.pos_hitpay_api_key,
        }

        endpoint = '/payment-requests'
        
        url = self.getApiURL(payment_method)+endpoint
        
        base_url = payment_method.get_base_url()
        return_url = urls.url_join(
            base_url, POS_HITPAY_NOTIFICATION_URL
        )
        webhook_url = urls.url_join(
            base_url, POS_HITPAY_NOTIFICATION_URL
        )
        method = 'POST'
        
        endpoint = ''

        payload = {
            'reference_number': data['referenceId'],
            'amount': data['amount'],
            'currency':  data['currency'],
            'redirect_url': return_url,
            'webhook': webhook_url,
            'name': self.getCustomerName(data['customer_name']),
            'email': self.getCustomerEmail(data['customer_email']),
            'channel': 'api_odoo'
        }

        terminal_id = payment_method.pos_hitpay_terminal_identifier

        if not self.isEmptyString(terminal_id):
            payload.update({'payment_methods[]': 'wifi_card_reader'})
            payload.update({'wifi_terminal_id': terminal_id})

        _logger.info(
            "CreatePaymentRequest Payload for %s :",
            pprint.pformat(payload),
        )
 
        try:
            if method == 'GET':
                res = requests.get(url, params=payload, headers=headers, timeout=10)
            else:
                res = requests.post(url, data=dict(payload), headers=headers, timeout=10)
                _logger.info(
                    "Response for %s :\n%s",
                    endpoint, pprint.pformat(payload),
                )
        except requests.exceptions.RequestException as err:
            return self.errorHandler.handleError('createPaymentRequest', err)
        
        response = json.loads(res.text)
                
        response['domain'] = self.getDomain(payment_method)
        response['api_domain'] = self.getApiDomain(payment_method)
        
        _logger.info(
                    "Response for %s :\n%s",
                    endpoint, pprint.pformat(response),
                )

        return response

    def getPaymentStatus(self, payment_method, payment_request_id):
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'X-Requested-With': 'XMLHttpRequest',
            'X-BUSINESS-API-KEY': payment_method.pos_hitpay_api_key,
        }
        
        endpoint = '/payment-requests/'
        
        url = self.getApiURL(payment_method) + endpoint + quote(str(payment_request_id), safe="")
  
        try:
            res = requests.get(url, headers=headers, timeout=10)
        except requests.exceptions.RequestException as err:
            return self.errorHandler.handleError('getPaymentStatus', err)

        response = json.loads(res.text)
        #response['status'] = 'completed'
        return response
    
    def deletePaymentRequest(self, payment_method, payment_request_id):
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'X-Requested-With': 'XMLHttpRequest',
            'X-BUSINESS-API-KEY': payment_method.pos_hitpay_api_key,
        }
       
        endpoint = '/payment-requests/'
        
        url = self.getApiURL(payment_method) + endpoint + quote(str(payment_request_id), safe="")

        _logger.info(
            "DeletePaymentRequest URL for %s :",
            pprint.pformat(url),
        )
  
        try:
            res = requests.delete(url, headers=headers, timeout=10)
        except requests.exceptions.RequestException as err:
            return self.errorHandler.handleError('deletePaymentRequest', err)

        response = json.loads(res.text)

        _logger.info(
            "DeletePaymentRequest Response for %s :\n%s",
            endpoint, pprint.pformat(response),
        )
        
        return response

    def cancelReader(self, payment_method):
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'X-Requested-With': 'XMLHttpRequest',
            'X-BUSINESS-API-KEY': payment_method.pos_hitpay_api_key,
        }

        endpoint = '/readers/cancel'

        url = self.getApiURL(payment_method)+endpoint

        payload = {'reader_id': payment_method.pos_hitpay_terminal_identifier}

        # The cashier waits on this call, so give up sooner than the other calls.
        try:
            res = requests.post(url, data=payload, headers=headers, timeout=3)
        except requests.exceptions.RequestException as err:
            return self.errorHandler.handleError('cancelReader', err)

        # A successful cancel returns 204 with no body.
        if not res.ok:
            try:
                message = json.loads(res.text).get('message')
            except ValueError:
                message = res.text
            return self.errorHandler.handleError('cancelReader', message, res.status_code)

        return {'success': True}

    def refundPayment(self, payment_method, payload, idempotency_key=None):
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'X-Requested-With': 'XMLHttpRequest',
            'X-BUSINESS-API-KEY': payment_method.pos_hitpay_api_key,
        }
        if idempotency_key:
            headers['Idempotency-Key'] = idempotency_key
        
        endpoint = '/refund'
        
        url = self.getApiURL(payment_method)+endpoint

        try:
            res = requests.post(url, data=dict(payload), headers=headers, timeout=10)
        except requests.exceptions.RequestException as err:
            raise UserError('Refund Failed. %s' % err)

        try:
            response = res.json()
        except ValueError:
            _logger.warning(
                "HitPay refund returned a non-JSON response (HTTP %s): %s",
                res.status_code,
                res.text[:1000],
            )
            response = {'message': 'HitPay returned an invalid response.'}
        if not isinstance(response, dict):
            _logger.warning(
                "HitPay refund returned a non-object JSON response (HTTP %s).",
                res.status_code,
            )
            response = {'message': 'HitPay returned an invalid response.'}
        response['_http_status'] = res.status_code

        return response
        
    
