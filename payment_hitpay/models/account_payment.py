from odoo import models, fields


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    hitpay_payment_status = fields.Char('Hitpay Transaction Status')
    hitpay_payment_id = fields.Char('Hitpay Payment ID')
    hitpay_transaction_id = fields.Char('Hitpay Transaction ID')
    hitpay_payment_request_id = fields.Char('Hitpay Payment Request ID')
    hitpay_payment_amount = fields.Char('Hitpay Payment Amount')
    hitpay_payment_currency = fields.Char('Hitpay Payment Currency')
    hitpay_refund_id = fields.Char('Hitpay Refund ID')
    hitpay_refund_amount = fields.Char('Hitpay Refunded Amount')
    hitpay_refund_currency = fields.Char('Hitpay Refunded Currency')
    hitpay_refund_createdat = fields.Char('Hitpay Refunded Date')
    
