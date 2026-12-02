import json
import pprint
from odoo import _
from odoo.exceptions import ValidationError
from odoo import models
from odoo.http import request
import logging

_logger = logging.getLogger(__name__)


class PaymentTransactionAfs(models.Model):
    _inherit = 'payment.transaction'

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
            if redirect_form_view:  # Some provider don't need a redirect form.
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
        """ Override of payment to return afs-specific rendering values.

        Note: self.ensure_one() from `_get_processing_values`

        :param dict processing_values: The generic and specific processing values of the transaction
        :return: The dict of provider-specific processing values.
        :rtype: dict
        """
        res = super()._get_specific_rendering_values(processing_values)
        if self.provider_code != 'afs':
            return res

        base_url = self.provider_id.get_base_url()

        transaction_ref = self.env['payment.transaction'].sudo().search([('reference', '=', self.reference)], limit=1)
        order_id = transaction_ref.sale_order_ids.id
        tx_ref = self.reference
        values = {'order_id': order_id, 'acquirer_id': self.provider_id.id, 'tx_ref': tx_ref}

        self.provider_id.get_afs_payment_data(values)

        afs_data = request.session['afs_values']

        # We are passing here afs_data and redirect url to send to the payment page, because the payment page is called
        # through a js code (session saved in browser) => payment_afs_templates.xml then js works when page loaded
        # check checkout_payment_page.xml and afs_checkout.js
        rendering_values = {
            'afs_data': json.dumps(afs_data),
            'api_url': base_url + '__call_checkout_payment_page/',
        }
        return rendering_values

    def _get_tx_from_notification_data(self, provider_code, notification_data):
        """ Override of payment to find the transaction based on afs data.

        :param str provider_code: The code of the provider that handled the transaction.
        :param dict notification_data: The notification data sent by the provider.
        :return: The transaction if found.
        :rtype: recordset of `payment.transaction`
        :raise ValidationError: If inconsistent data were received.
        :raise ValidationError: If the data match no transaction.
        """
        tx = super()._get_tx_from_notification_data(provider_code, notification_data)
        _logger.info('notification_data %s', pprint.pformat(notification_data))
        if provider_code != 'afs' or len(tx) == 1:
            return tx
        merchantReference = notification_data.get('merchantReference')

        if not merchantReference:
            raise ValidationError("afs: " + _("Received data with missing reference."))

        tx = self.search([('reference', '=', merchantReference), ('provider_code', '=', 'afs')])
        if not tx:
            raise ValidationError(
                "afs: " + _("No transaction found matching reference %s.", merchantReference)
            )
        return tx

    def _process_notification_data(self, notification_data):
        """ Override of payment to process the transaction based on afs data.

        Note: self.ensure_one()

        :param dict notification_data: The notification data sent by the provider.
        :return: None
        :raise ValidationError: If inconsistent data were received.
        """
        super()._process_notification_data(notification_data)
        if self.provider_code != 'afs':
            return

        status = notification_data.get('status', '')
        _logger.info('status :::::::::::::::::::::::::::::::: %s', pprint.pformat(status))

        if status == 'succeeded':
            self._set_done()
        else:
            self._set_canceled()
