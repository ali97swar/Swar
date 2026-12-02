# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.http import request


class PaymentCODController(http.Controller):
    _payment_url = '/payment/cod/cod_payment'

    @http.route(_payment_url, type='json', auth='public')
    def cod_payment(self, **data):

        request.env['payment.transaction'].sudo()._handle_notification_data('cod', data)
