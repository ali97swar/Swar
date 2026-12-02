# -*- coding: utf-8 -*-
# Powered by Kanak Infosystems LLP.
# © 2020 Kanak Infosystems LLP. (<https://www.kanakinfosystems.com>).

import logging
import pprint
import werkzeug
from werkzeug import urls

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class BenefitPayController(http.Controller):
    _response_url = '/payment/benefitpay/response'
    _cancel_url = '/payment/benefitpay/cancel'

    @http.route(_response_url, type='http', auth='public', csrf=False, save_session=False)
    def benefit_response(self, **data):
        _logger.info('Printing Request Headers %s', pprint.pformat(request.httprequest.headers))
        provider = request.env['payment.provider'].sudo().search([('code', '=', 'benefitpay')], limit=1)
        base_url = provider.get_base_url()
        url = urls.url_join(base_url, '/payment/benefitpay/redirect')
        return 'REDIRECT=%s' % url

    @http.route(_cancel_url, type='http', auth='public', csrf=False, save_session=False)
    def benefit_cancel(self, **data):
        provider = request.env['payment.provider'].sudo().search([('code', '=', 'benefitpay')], limit=1)
        base_url = provider.get_base_url()
        url = urls.url_join(base_url, '/payment/benefitpay/cancel')
        return 'REDIRECT=%s' % url

    @http.route('/payment/benefitpay/redirect', type='http', auth='public', csrf=False, save_session=False)
    def benefitpay_form_feedback(self, **data):
        if data.get('ErrorText'):
            data.update({'status': 'error', 'error_msg': data.get('ErrorText')})
        _logger.info('BenefitPay: entering benefitpay_form_feedback with post data %s', pprint.pformat(data))
        transaction_ref = request.env['payment.transaction'].sudo().search(
            [('benefitpay_payment_id', '=', data.get('paymentid'))], limit=1)

        if transaction_ref:
            transaction_ref['provider_reference'] = data.get('paymentid')
            reference = transaction_ref['reference']
            _logger.info('transaction_ref %s', pprint.pformat(transaction_ref.read()))
            print("transaction_ref", transaction_ref.read())
            request.env['payment.transaction'].sudo()._handle_notification_data('benefitpay', dict(data, merchantReference=reference))

        return request.redirect('/payment/status')

    @http.route('/payment/benefitpay/cancel', type='http', auth='public', csrf=False, save_session=False)
    def benefitpay_cancel(self, **post):
        _logger.info("BenefitPay: Cancel request received with data: %s", post)
        if 'paymentid' in post:
            transaction_ref = request.env['payment.transaction'].sudo().search([('benefitpay_payment_id', '=', post.get('paymentid'))], limit=1)
            _logger.info("Transaction found: %s", transaction_ref.read())
            transaction_ref.update({
                'state': 'cancel'
            })
            _logger.info("Transaction updated: %s", transaction_ref)
        return request.redirect('/shop/confirmation')

        # return request.redirect('/payment/status')
