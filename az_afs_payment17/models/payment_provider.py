import pprint

from odoo import fields, models, api, _
import json
from werkzeug import urls
import requests
from odoo.http import request
import logging
from base64 import b64encode
from odoo.exceptions import ValidationError, UserError
from datetime import datetime
from urllib.error import HTTPError
from ..controllers.main import AfsController
import dateutil.parser
import pytz

_logger = logging.getLogger(__name__)


class AcquirerAfs(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(selection_add=[('afs', 'Afs')], ondelete={'afs': 'set default'})
    merchant_id = fields.Char('Merchant ID', required=False)
    merchant_name = fields.Char('Merchant Name', required=False)
    password = fields.Char('Password', required=False)

    @api.model
    def _get_compatible_providers(self, *args, is_validation=False, **kwargs):
        """ Override of `payment` to filter out Afs providers for validation operations. """
        providers = super()._get_compatible_providers(*args, is_validation=is_validation, **kwargs)

        if is_validation:
            providers = providers.filtered(lambda p: p.code != 'afs')
        return providers

    def get_afs_payment_data(self, values):

        afs_tx_values = dict()
        provider_id = self
        base_url = provider_id.get_base_url()
        order_id = values.get('order_id')
        tx_ref = values.get('tx_ref')
        order = self.env['sale.order'].sudo().browse(int(values.get('order_id')))
        reference = order.name
        description = order.name
        # reference_values = int(order_id) and {'sale_order_ids': [(4, int(order_id))]} or {}
        # reference_nu = self.env['payment.transaction'].sudo()._compute_reference(self.code, prefix=reference)
        afs_session_data = json.dumps({
            "apiOperation": "INITIATE_CHECKOUT",
            "order": {
                "amount": order.amount_total,
                "currency": "BHD",
                "id": order_id,
                "description": description,
                # "reference": reference_nu
                "reference": tx_ref
            },
            "interaction": {
                "operation": "PURCHASE",
                'returnUrl': urls.url_join(base_url, AfsController._return_url),
                'cancelUrl': urls.url_join(base_url, AfsController._cancel_url),
                "merchant": {
                    "name": provider_id.merchant_id,
                },
                "displayControl": {
                    "billingAddress": "HIDE",
                }
            }
        })
        afs_tx_values['session_id'] = provider_id.sudo()._create_afs_session(afs_session_data)
        # print("afs_tx_values", afs_tx_values)

    def _afs_request(self, url, data, method='POST'):
        self.ensure_one()
        url = urls.url_join("https://afs.gateway.mastercard.com/api/rest/version/69/merchant/", url)
        if self.merchant_id and self.password and self.merchant_name:
            user = 'merchant.%s' % self.merchant_id
            password = self.password
            headers = {
                "Authorization": "Basic {}".format(
                    b64encode(bytes(f"{user}:{password}", "utf-8")).decode("ascii")
                )
            }
        else:
            raise ValidationError("Please add all configuration details For Afs")
        resp = requests.request(method, url, data=data, headers=headers)

        if not resp.ok and self._context.get('afs_manual_payment') and (
                400 <= resp.status_code < 500 and resp.json().get('error', {}).get('code')):
            try:
                resp.raise_for_status()
            except HTTPError:
                afs_error = resp.json().get('error', {}).get('message', '')
                error_msg = " " + (_("afs gave us the following info about the problem: '%s'") % afs_error)
                _logger.error(error_msg)
                raise ValidationError(error_msg)
        return resp.json()

    def _create_afs_session(self, kwargs):
        self.ensure_one()
        values = json.loads(kwargs)

        if self.code == 'afs':
            request.session['provider'] = self.code
        else:
            request.session['provider'] = None
        if not self.merchant_id:
            raise ValidationError("Please add all configuration details For Afs")
        else:
            resp = self._afs_request(url=self.merchant_id + '/session', data=kwargs)

            if resp and resp['result'] != 'ERROR':
                resp['order'] = values['order']['id']
                resp['reference'] = values['order']['reference']
                resp['description'] = 'Ordered goods',
                resp['amount'] = values['order']['amount']
                resp['currency'] = values['order']['currency']
                resp['returnUrl'] = values['interaction']['returnUrl']
                resp['cancelUrl'] = values['interaction']['cancelUrl']
                resp['merchant_name'] = self.merchant_name
                resp['merchant_id'] = self.merchant_id

                request.session['afs_values'] = resp
                if resp:
                    if resp['result'] == 'ERROR':
                        error_msg = resp['error']['explanation']
                        raise ValidationError(error_msg)
                    else:
                        return resp['session']['id']

    @api.model
    def _setup_payment_method(self, code):
        if code not in ('none', 'custom') and not self._get_provider_payment_method(code):
            providers_description = dict(self._fields['code']._description_selection(self.env))
            self.env['account.payment.method'].sudo().create({
                'name': providers_description[code],
                'code': code,
                'payment_type': 'inbound',
            })
