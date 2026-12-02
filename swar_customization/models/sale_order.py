from odoo import fields, models, api, _
from odoo.exceptions import ValidationError, UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    rental_employee_id = fields.Many2one('hr.employee', string='Employee')
    is_approved = fields.Boolean(copy=False)
    is_refused = fields.Boolean(copy=False)
    is_approved_cancel = fields.Boolean(copy=False)
    can_confirm_so = fields.Boolean(compute="compute_can_confirm_so", copy=False)

    advance_payment_id = fields.Many2one('account.payment', string='Advance Payment')
    advance_payment_amount = fields.Monetary(related='advance_payment_id.amount', string="Advance payment amount")
    advance_payment_ids = fields.Many2many(
        comodel_name='account.payment',
        relation='sale_order_account_payment_rel',
        column1='sale_id',
        column2='payment_id',
        string='Linked Advance Payments',
        copy=False,
        help='Payments (customer advance / credit) linked to this sales order.'
    )

    driver_id = fields.Many2one('hr.employee', string="Driver", domain="[('job_id.is_driver','=',True)]")
    driver_domain = fields.Char(compute="_get_driver_domain")
    order_note = fields.Text(string="Schedule Note")
    is_tool = fields.Boolean('Tools', default=False)

    booking_date = fields.Date(string="Booking Date", compute="_compute_booking_fields", store=True)
    booking_from_hour = fields.Char(string="Booking From", compute="_compute_booking_fields", store=True)
    booking_to_hour = fields.Char(string="Booking To", compute="_compute_booking_fields", store=True)

    commission_amount = fields.Monetary(
        string='Commission Amount',
        currency_field='currency_id',
        help='Auto-calculated commission for the employee who created the contract.'
    )
    commission_employee_id = fields.Many2one(
        'hr.employee',
        string='Commission Employee',
        help='Employee who will receive the commission for this contract.'
    )
    commission_paid = fields.Boolean(string="Commission Paid", default=False)
    partner_name = fields.Char(
        string='Partner Name',
        related='partner_id.name',
        store=True,
        readonly=True,
        index=True,
    )
    partner_name_nospace = fields.Char(
        string='Partner name (no-space)',
        compute='_compute_partner_name_nospace',
        store=True,
        search='_search_partner_name_nospace'
    )

    @api.depends('partner_id.name')
    def _compute_partner_name_nospace(self):
        for order in self:
            order.partner_name_nospace = (order.partner_id.name or '').replace(' ', '')

    @api.model
    def _search_partner_name_nospace(self, operator, value):
        # normalize search term by removing spaces, and search partner name ilike the normalized term
        if not value:
            return []
        val = value.replace(' ', '')
        return [('partner_id.name', 'ilike', val)]


    @api.depends('schedule')
    def _get_driver_domain(self):
        for record in self:
            drivers = self.env['hr.employee'].sudo().search(
                [('job_id.is_driver', '=', True), ('schedule', '=', record.schedule)])
            if drivers:
                record.driver_domain = [('id', 'in', drivers.ids)]
            else:
                record.driver_domain = []

    @api.depends('rental_start_date', 'rental_return_date')
    def _compute_booking_fields(self):
        for order in self:
            start = fields.Datetime.context_timestamp(order, order.rental_start_date) if order.rental_start_date else False
            end = fields.Datetime.context_timestamp(order, order.rental_return_date) if order.rental_return_date else False

            order.booking_date = start.date() if start else False
            order.booking_from_hour = start.strftime('%I:%M') if start else ''
            order.booking_to_hour = end.strftime('%I:%M') if end else ''

    def approve_so(self):
        self.message_post(
            body=_("Quotation %s has been approved ", self._get_html_link(title=self.name)))
        self.write({'is_approved': True})

    def approved_and_cancel(self):
        self.message_post(
            body=_("Cancel Quotation  %s Allowed ", self._get_html_link(title=self.name)))
        self.write({'is_approved_cancel': True})

    @api.depends('contract_type', 'is_approved')
    def compute_can_confirm_so(self):
        for rec in self:
            rec.can_confirm_so = False
            if rec.contract_type == 'free':
                if rec.is_approved:
                    rec.can_confirm_so = True

            else:
                rec.can_confirm_so = True

    def _prepare_invoice(self):
        invoice_vals = super(SaleOrder, self)._prepare_invoice()
        date = self.rental_start_date.date() if self.is_rental_order else self.date_order.date()
        invoice_vals.update({
            'rental_employee_id': self.rental_employee_id.id,
            'schedule': self.schedule,
            'invoice_date': date,
        })
        return invoice_vals

    # def _prepare_confirmation_values(self):
    #     """ Prepare the sales order confirmation values.
    #
    #     Note: self can contain multiple records.
    #
    #     :return: Sales Order confirmation values
    #     :rtype: dict
    #     """
    #     return {
    #         'state': 'sale'
    #         # 'date_order': fields.Datetime.now()  ← DO NOT set it here
    #     }

    def _prepare_confirmation_values(self):
        """Prepare the sales order confirmation values.

        This combines the base method logic and adds custom logic for subscriptions.
        """
        values = {'state': 'sale'}

        # If all records are subscriptions, set the subscription_state
        if all(self.mapped('is_subscription')):
            values['subscription_state'] = '3_progress'

        return values

    def action_confirm(self):
        for record in self:
            if record.is_rental_order:
                # if not record.driver_id:
                if record.schedule and not record.driver_id:
                    raise UserError(
                        'You cannot confirm a rental order without setting a driver. Please add.')
        return super().action_confirm()

    def action_open_advance_payment_wizard(self):
        self.ensure_one()
        return {
            'name': _('Add Advance Payment'),
            'type': 'ir.actions.act_window',
            'res_model': 'sale.rental.advance.payment.wizard',
            'view_mode': 'form',
            'view_id': self.env.ref('swar_customization.view_rental_advance_payment_wizard_form').id,
            'target': 'new',
            'context': {'default_order_id': self.id},
        }


class AccountMove(models.Model):
    _inherit = 'account.move'

    schedule = fields.Selection([
        ('dumistan', 'Dumistan'),
        ('qalali', 'Qalali'),
        ('jidali', 'Jid Ali'),
        ('karbabad', 'Karbabad'),
    ], string='Schedule')

    rental_employee_id = fields.Many2one('hr.employee', string='Employee')
