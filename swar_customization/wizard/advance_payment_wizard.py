import datetime

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class SaleRentalAdvancePaymentWizard(models.TransientModel):
    _name = 'sale.rental.advance.payment.wizard'
    _description = 'Wizard to add advance payment to a rental order'

    order_id = fields.Many2one('sale.order', string='Rental Order', readonly=True, required=True)
    currency_id = fields.Many2one('res.currency', string="Currency", readonly=True, default=lambda self: self.env.company.currency_id)
    advance_amount = fields.Monetary(string='Advance Amount', currency_field='currency_id', required=True)
    # journal_id = fields.Many2one('account.journal', string='Journal', required=True, domain="[('type','=','bank')]")
    journal_id = fields.Many2one('account.journal', string='Journal', required=True, domain="[('type','in', ['bank', 'cash'])]")
    date = fields.Date('Payment Date', required=True, default=datetime.datetime.now().date())

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        order_id = self._context.get('default_order_id')
        if order_id:
            res['order_id'] = order_id
        return res

    def action_apply_advance(self):
        self.ensure_one()
        order = self.order_id

        # if not order.is_rental_contract:
        if not order.is_rental_order:
            raise ValidationError(_("This is not a rental order."))
        # if order.state != 'draft':
        #     raise ValidationError(_("You can only add an advance to a draft order."))
        if order.advance_payment_id:
            raise ValidationError(_("An advance payment already exists."))
        if self.advance_amount <= 0:
            raise ValidationError(_("Advance amount must be greater than zero."))

        payment_vals = {
            'partner_id': order.partner_id.id,
            'partner_type': 'customer',
            'payment_type': 'inbound',
            'payment_method_id': self.env.ref('account.account_payment_method_manual_in').id,
            'journal_id': self.journal_id.id,
            'amount': self.advance_amount,
            'date': self.date,
            'is_advance_payment': True,
            'ref': _('Advance Payment for Rental Order %s') % order.name,
            'currency_id': order.company_id.currency_id.id,
        }
        payment = self.env['account.payment'].create(payment_vals)
        payment.action_post()
        order.advance_payment_id = payment.id

        return {'type': 'ir.actions.act_window_close'}