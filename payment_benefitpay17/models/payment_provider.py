# Part of Odoo. See LICENSE file for full copyright and licensing details.

import binascii
import json
import logging
import pprint
import requests

from Crypto.Cipher import AES
from urllib.parse import quote, unquote_plus, urlparse, parse_qs
from werkzeug import urls

from odoo import _, api, fields, models
from odoo.addons.payment_benefitpay17.controllers.main import BenefitPayController
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(selection_add=[('benefitpay', "BenefitPay")], ondelete={'benefitpay': 'set default'})

    benefitpay_id = fields.Char(string='Tranportal ID', required_if_provider='benefitpay', groups='base.group_user')
    benefitpay_password = fields.Char(string='Tranportal Password', required_if_provider='benefitpay', groups='base.group_user')
    benefitpay_resource_key = fields.Char(string='Resource Key', required_if_provider='benefitpay', groups='base.group_user')
    benefitpay_app_id = fields.Char(string='App ID', groups='base.group_user')
    benefitpay_secret_key = fields.Char(string='Secret Key', groups='base.group_user')
    benefitpay_merchant_name = fields.Char(string='Merchant Name', groups='base.group_user')
    benefitpay_mcc = fields.Char(string='MCC', groups='base.group_user')
    benefitpay_merchant_city = fields.Char(string='Merchant City', groups='base.group_user', default='Manama')
    benefitpay_country = fields.Char(string='Country', groups='base.group_user', default='BH')

    def _get_redirect_form_view(self, is_validation=False):
        self.ensure_one()
        return self.redirect_form_view_id

    def _benefitpay_get_api_url(self):
        if self.state == 'enabled':
            return 'https://www.benefit-gateway.bh/payment/API/hosted.htm'
        else:
            return 'https://test.benefit-gateway.bh/payment/API/hosted.htm'

    def _compute_feature_support_fields(self):
        super()._compute_feature_support_fields()
        self.filtered(lambda p: p.code == 'benefitpay').update({
            'support_tokenization': True,
        })

    @api.model
    def _get_compatible_providers(self, *args, is_validation=False, **kwargs):
        providers = super()._get_compatible_providers(*args, is_validation=is_validation, **kwargs)
        if is_validation:
            providers = providers.filtered(lambda p: p.code != 'benefitpay')
        return providers

    def _benefit_make_request(self, payload=None, method='POST'):
        self.ensure_one()

        url = self._benefitpay_get_api_url()

        # Currency check — BHD only
        currency_code = payload.get('currency')
        if currency_code:
            bhd_curr = self.env['res.currency'].search([('name', '=', currency_code)], limit=1)
            currency_name = bhd_curr.name if bhd_curr else None
        else:
            currency_name = None

        if str(currency_name) != str(self.env.ref('base.BHD').name):
            raise UserError(_("BenefitPay supports BHD currency only!"))

        base_url = self.get_base_url()

        # Build plain data exactly as the official BenefitAPI.py sample specifies
        plain_data = json.dumps([{
            'action': '1',
            'currencycode': '048',
            'cardType': 'D',
            'amt': '%.3f' % payload.get('amount'),
            'password': self.benefitpay_password,
            'id': self.benefitpay_id,
            'resourceKey': self.benefitpay_resource_key,
            'trackId': payload.get('tx_ref'),
            'responseURL': urls.url_join(base_url, BenefitPayController._response_url),
            'errorURL': urls.url_join(base_url, BenefitPayController._cancel_url),
            'udf1': self.benefitpay_merchant_name or '',
            'udf2': self.benefitpay_mcc or '',
            'udf3': self.benefitpay_merchant_city or 'Manama',
            'udf4': self.benefitpay_country or 'BH',
            'udf5': '',
        }])

        encrypted_data = self.encryptAES(plain_data)
        payload1 = json.dumps([{
            'id': self.benefitpay_id,
            'trandata': encrypted_data,
        }])

        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'charset': 'utf8',
        }

        try:
            response = requests.request(method, url, headers=headers, data=payload1, timeout=30)

            try:
                response.raise_for_status()
            except requests.exceptions.HTTPError:
                _logger.exception("Invalid API request at %s with data:\n%s", url, pprint.pformat(payload))
                raise ValidationError("BenefitPay: " + _(
                    "The communication with the API failed. Response: '%s'", response.text
                ))

            resp_data = response.json()
            if not resp_data or not isinstance(resp_data, list):
                raise ValidationError("BenefitPay: " + _("Empty or invalid response from API."))

            resp = resp_data[0]
            _logger.info("BenefitPay: Hosted API response: %s" % resp)

            status = str(resp.get('status', ''))
            result = resp.get('result', '')

            if status != '1':
                error_msg = (
                    resp.get('errorText')
                    or resp.get('result')
                    or resp.get('error')
                    or resp.get('message')
                    or (_("Payment failed. Status: %s") % status)
                )
                _logger.error("BenefitPay: Payment failed. Full response: %s" % resp)
                raise ValidationError("BenefitPay: " + error_msg)

            payload.update({'from_url': result})

        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            _logger.exception("Unable to reach endpoint at %s", url)
            raise ValidationError("BenefitPay: " + _("Could not establish the connection to the API."))

        # Store PaymentID on the transaction
        payment_transaction = self.env['payment.transaction'].sudo().search(
            [('reference', '=', payload.get('tx_ref'))], limit=1
        )
        if payment_transaction and result:
            parsed_url = urlparse(result)
            query_params = parse_qs(parsed_url.query)
            payment_id = query_params.get('PaymentID', [None])[0]
            if payment_id:
                payment_transaction.update({'benefitpay_payment_id': str(payment_id)})

        return resp

    def encryptAES(self, plain_data):
        """Encrypt using AES-CBC exactly as the official BenefitAPI.py sample."""
        date = quote(plain_data)           # use quote(), NOT url_quote_plus()
        raw = self._pad(date)
        iv = 'PGKEYENCDECIVSPC'.encode('utf8')
        cipher = AES.new(self.benefitpay_resource_key.encode('utf8'), AES.MODE_CBC, iv)
        encrypted_text = cipher.encrypt(raw.encode('utf8'))
        return binascii.hexlify(bytearray(encrypted_text)).upper().decode('utf8')

    def decrypt(self, enc):
        """Decrypt using AES-CBC exactly as the official BenefitAPI.py sample."""
        iv = 'PGKEYENCDECIVSPC'.encode('utf8')
        encryptedData = binascii.unhexlify(enc)
        cipher = AES.new(self.benefitpay_resource_key.encode('utf8'), AES.MODE_CBC, iv)
        return unquote_plus(self._unpad(cipher.decrypt(encryptedData).decode('utf8')))

    def _pad(self, s):
        bs = AES.block_size
        return s + (bs - len(s) % bs) * chr(bs - len(s) % bs)

    @staticmethod
    def _unpad(s):
        return s[:-ord(s[len(s)-1:])]
