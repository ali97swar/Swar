# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
import logging
import pprint

import requests
import werkzeug
from werkzeug import urls

from odoo import http
from odoo.exceptions import ValidationError
# from odoo.addons.payment import setup_provider, reset_payment_provider

from odoo.http import request
from datetime import datetime

_logger = logging.getLogger(__name__)


class AfsController(http.Controller):
    _cancel_url = '/payment/afs/cancel/'
    _return_url = '/payment/afs/dpn/'

    @http.route(_cancel_url, type='http', auth='public', csrf=False, save_session=False)
    def afs_cancel(self, **post):
        # print("I am HERE :=(")
        """ When the user cancels its Afs payment: GET on this route """
        _logger.info('111111111111Beginning Afs cancel with post data %s', pprint.pformat(post))
        post['id'] = request.session['afs_values']['order']
        post['reference'] = request.session['afs_values']['reference']
        post['status'] = 'requires_payment_method'
        _logger.info('222222222222Beginning Afs cancel with post data %s', pprint.pformat(post))

        # transaction_ref = request.env['payment.transaction'].sudo().search([('reference', '=', post['reference'])], limit=1)
        # transaction_ref.update({
        #     'state': 'cancel'
        # })
        # # return request.redirect('/payment/status')
        #
        # return request.redirect('/shop/confirmation')

        request.env['payment.transaction'].sudo()._handle_notification_data('afs',
                                                                            dict(post, merchantReference=post['reference']))
        return request.redirect('/payment/status')

    @http.route(_return_url, type='http', auth='public', csrf=False, save_session=False)
    # @http.route(['/payment/afs/dpn'], type='http', auth='public', csrf=False, website=True, sitemap=False)
    def afs_success(self, **kwargs):
        # print("YES! I am HERE :=)")
        _logger.info('33333333333333Beginning Afs start with post data %s', pprint.pformat(kwargs))  # debug
        kwargs['order'] = request.session['afs_values']['order']
        kwargs['reference'] = request.session['afs_values']['reference']
        kwargs['status'] = 'succeeded'
        _logger.info('44444444444444Beginning Afs start with post data %s', pprint.pformat(kwargs))  # debug

        # request.env['payment.transaction'].sudo()._handle_notification_data('afs', kwargs)
        # transaction_ref = request.env['payment.transaction'].sudo().search([('reference', '=', kwargs['reference'])], limit=1)
        # transaction_ref.update({
        #     'state': 'done'
        # })
        # return request.redirect('/shop/confirmation')

        request.env['payment.transaction'].sudo()._handle_notification_data('afs',
                                                                            dict(kwargs, merchantReference=kwargs['reference']))
        return request.redirect('/payment/status')

    @http.route('/__call_checkout_payment_page', type='http', auth='public', website=True)
    def _call_js_checkout_page(self, **data):
        if 'afs_data' in data:
            a_data = json.loads(data['afs_data'])
            afs_data = {
                'session_id': a_data['session']['id'],
                'tran_ref': a_data['reference'],
                'provider': 'afs',
                'result': a_data.get('result', 'ERROR'),
                'error': {
                    'explanation': 'An error occurred' if a_data.get('result') == 'ERROR' else ''
                }
            }
            # print("afs_data", afs_data)
            return request.render('az_afs_payment17.afs_show_checkout_payment_page', {'data': afs_data})
        else:
            return "No data received to process", 400

