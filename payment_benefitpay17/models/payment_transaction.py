import json
import logging
import pprint
from werkzeug import urls
from odoo import _, models, fields
from odoo.exceptions import UserError, ValidationError
from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment_benefitpay17.controllers.main import BenefitPayController

_logger = logging.getLogger(__name__)
import binascii
from Crypto.Cipher import AES


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    benefitpay_payment_id = fields.Char('Payment ID')

    def _get_benefitpay_decrypted_data(self, enc, acquirer=False):
        if not acquirer:
            return json.loads(self.acquirer_id.decrypt(enc))[0]
        return json.loads(acquirer.decrypt(enc))[0]

    def _get_processing_values(self):
        """ Return the values used to process the transaction.

        The values are returned as a dict containing entries with the following keys:

        - `provider_id`: The provider handling the transaction, as a `payment.provider` id.
        - `provider_code`: The code of the provider.
        - `reference`: The reference of the transaction.
        - `amount`: The rounded amount of the transaction.
        - `currency_id`: The currency of the transaction, as a `res.currency` id.
        - `partner_id`: The partner making the transaction, as a `res.partner` id.
        - Additional provider-specific entries.

        Note: `self.ensure_one()`

        :return: The processing values.
        :rtype: dict
        """
        self.ensure_one()

        processing_values = {
            'provider_id': self.provider_id.id,
            'provider_code': self.provider_code,
            'reference': self.reference,
            'amount': self.amount,
            'currency_id': self.currency_id.id,
            'partner_id': self.partner_id.id,
        }

        # Complete generic processing values with provider-specific values.
        processing_values.update(self._get_specific_processing_values(processing_values))
        _logger.info(
            "generic and provider-specific processing values for transaction with reference "
            "%(ref)s:\n%(values)s",
            {'ref': self.reference, 'values': pprint.pformat(processing_values)},
        )

        # Render the html form for the redirect flow if available.
        if self.operation in ('online_redirect', 'validation'):
            # redirect_form_view = self.provider_id._get_redirect_form_view(is_validation=self.operation == 'validation')
            redirect_form_view = self.provider_id.redirect_form_view_id
            if redirect_form_view:
                rendering_values = self._get_specific_rendering_values(processing_values)
                _logger.info(
                    "provider-specific rendering values for transaction with reference "
                    "%(ref)s:\n%(values)s",
                    {'ref': self.reference, 'values': pprint.pformat(rendering_values)},
                )
                redirect_form_html = self.env['ir.qweb']._render(redirect_form_view.id, rendering_values)
                processing_values.update(redirect_form_html=redirect_form_html)

        return processing_values

    def _get_specific_rendering_values(self, processing_values):
        """ Override of payment to return BenefitPay-specific rendering values.

        Note: self.ensure_one() from `_get_processing_values`

        :param dict processing_values: The generic and specific processing values of the transaction
        :return: The dict of provider-specific processing values.
        :rtype: dict
        """
        res = super()._get_specific_rendering_values(processing_values)
        if self.provider_code != 'benefitpay':
            return res

        # Initiate the payment and retrieve the payment link data.
        base_url = self.provider_id.get_base_url()
        payload = {
            'tx_ref': self.reference,
            'amount': self.amount,
            'currency': self.currency_id.name,
            'redirect_url': urls.url_join(base_url, BenefitPayController._response_url),
            'customer': {
                'email': self.partner_email,
                'name': self.partner_name,
                'phonenumber': self.partner_phone,
            },
            'customizations': {
                'title': self.company_id.name,
                'logo': urls.url_join(base_url, f'web/image/res.company/{self.company_id.id}/logo'),
            },
        }

        payment_link_data = self.provider_id._benefit_make_request(payload=payload)

        rendering_values = {
            'api_url': payment_link_data['result'],
        }
        return rendering_values

    def _send_payment_request(self):
        """ Override of payment to send a payment request to BenefitPay.

        Note: self.ensure_one()

        :return: None
        :raise UserError: If the transaction is not linked to a token.
        """
        super()._send_payment_request()
        if self.provider_code != 'benefitpay':
            return

        if not self.token_id:
            raise UserError("BenefitPay: " + _("The transaction is not linked to a token."))

        first_name, last_name = payment_utils.split_partner_name(self.partner_name)
        data = {
            'token': self.token_id.provider_ref,
            'email': self.token_id.benefit_customer_email,
            'amount': self.amount,
            'currency': self.currency_id.name,
            'country': self.company_id.country_id.code,
            'tx_ref': self.reference,
            'first_name': first_name,
            'last_name': last_name,
            'ip': payment_utils.get_customer_ip_address(),
        }

        # Make the payment request to BenefitPay.
        response_content = self.provider_id._benefit_make_request(payload=data)

        _logger.info(
            "payment request response for transaction with reference %s:\n%s",
            self.reference, pprint.pformat(response_content)
        )
        self._handle_notification_data('benefitpay', response_content['data'])

    def decrypt(self, enc):
        iv = 'PGKEYENCDECIVSPC'.encode('utf8')
        encryptedData = binascii.unhexlify(enc)
        provider = self.env['payment.provider'].sudo().search([('code', '=', 'benefitpay')], limit=1)
        _logger.info('enc :::::::::::::::::::::::::::::::: %s', pprint.pformat(enc))
        _logger.info('self.provider_id.benefitpay_resource_key :::::::::::::::::::::::::::::::: %s', pprint.pformat(provider.benefitpay_resource_key))
        if provider and provider.benefitpay_resource_key:
            cipher = AES.new(provider.benefitpay_resource_key.encode('utf8'), AES.MODE_CBC, iv)
        return urls.url_unquote_plus(self._unpad(cipher.decrypt(encryptedData).decode('utf8')))

    def _pad(self, s):
        return s + (AES.block_size - len(s) % AES.block_size) * chr(AES.block_size - len(s) % AES.block_size)

    def _unpad(self, s):
        return s[:-ord(s[len(s)-1:])]

    def _get_tx_from_notification_data(self, provider_code, notification_data):
        """ Override of payment to find the transaction based on BenefitPay data.

        :param str provider_code: The code of the provider that handled the transaction.
        :param dict notification_data: The notification data sent by the provider.
        :return: The transaction if found.
        :rtype: recordset of `payment.transaction`
        :raise ValidationError: If inconsistent data were received.
        :raise ValidationError: If the data match no transaction.
        """
        tx = super()._get_tx_from_notification_data(provider_code, notification_data)
        _logger.info('notification_data %s', pprint.pformat(notification_data))
        if provider_code != 'benefitpay' or len(tx) == 1:
            return tx
        merchantReference = notification_data.get('merchantReference')

        if not merchantReference:
            raise ValidationError("BenefitPay: " + _("Received data with missing reference."))

        tx = self.search([('reference', '=', merchantReference), ('provider_code', '=', 'benefitpay')])
        if not tx:
            raise ValidationError(
                "BenefitPay: " + _("No transaction found matching reference %s.", merchantReference)
            )
        return tx

    def _process_notification_data(self, notification_data):
        """ Override of payment to process the transaction based on BenefitPay data.

        Note: self.ensure_one()

        :param dict notification_data: The notification data sent by the provider.
        :return: None
        :raise ValidationError: If inconsistent data were received.
        """
        super()._process_notification_data(notification_data)
        if self.provider_code != 'benefitpay':
            return

        trandata = notification_data.get('trandata')

        decrypt_trandata = self.decrypt(trandata)
        _logger.info('Decrypt trandata :::::::::::::::::::::::::::::::: %s', pprint.pformat(decrypt_trandata))

        if not decrypt_trandata:
            raise ValidationError("BenefitPay: " + _("Could not get Transaction Data."))

        # result = decrypt_trandata.get('result')
        parsed_data = json.loads(decrypt_trandata)
        trn = parsed_data[0]
        result = trn.get('result', '')
        _logger.info('result :::::::::::::::::::::::::::::::: %s', pprint.pformat(result))

        if result == 'CAPTURED':
            self._set_done()
        else:
            self._set_canceled()

    def _benefit_tokenize_from_notification_data(self, notification_data):
        """ Create a new token based on the notification data.

        Note: self.ensure_one()

        :param dict notification_data: The notification data sent by the provider.
        :return: None
        """
        self.ensure_one()

        token = self.env['payment.token'].create({
            'provider_id': self.provider_id.id,
            'payment_method_id': self.payment_method_id.id,
            'payment_details': notification_data['card']['last_4digits'],
            'partner_id': self.partner_id.id,
            'provider_ref': notification_data['card']['token'],
            'benefit_customer_email': notification_data['customer']['email'],
        })
        self.write({
            'token_id': token,
            'tokenize': False,
        })
        _logger.info(
            "created token with id %(token_id)s for partner with id %(partner_id)s from "
            "transaction with reference %(ref)s",
            {
                'token_id': token.id,
                'partner_id': self.partner_id.id,
                'ref': self.reference,
            },
        )
