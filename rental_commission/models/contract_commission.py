# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)


class ContractCommission(models.Model):
    _name = 'contract.commission'
    _description = 'Rental Contract Commission'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_from desc'

    name = fields.Char(string='Reference', required=True, default=lambda self: _('New'))
    date_from = fields.Date(string='From Date', required=True)
    date_to = fields.Date(string='To Date', required=True)

    total_commission = fields.Monetary(string='Total Commission', readonly=True, currency_field='currency_id')

    state = fields.Selection([
        ('draft', 'Draft'),
        ('calculated', 'Calculated'),
        ('confirmed', 'Confirmed'),
        ('paid', 'Paid'),
        ('cancel', 'Canceled')
    ], default='draft', tracking=True)

    employee_id = fields.Many2one('hr.employee', string='Employee', required=True)
    user_id = fields.Many2one('res.users', string='Salesperson', related='employee_id.user_id', store=True,
                              readonly=True)

    payslip_id = fields.Many2one('hr.payslip', string='Payslip', readonly=True)

    commission_lines = fields.One2many('contract.commission.line', 'commission_id', string='Commission Lines')

    currency_id = fields.Many2one('res.currency', string='Currency',
                                  default=lambda self: self.env.company.currency_id)

    @api.model_create_multi
    def create(self, vals_list):
        """Generates a sequence number on creation."""
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('contract.commission') or _('New')
        return super().create(vals_list)

    def action_calculate_commissions(self):
        """Calculate commission lines based on real rental contracts from sale.order."""
        for commission in self:
            if commission.state != 'draft':
                raise UserError(_("You can calculate commissions only from the Draft state."))

            if not commission.date_from or not commission.date_to:
                raise UserError(_("Please set both 'From Date' and 'To Date' before calculating commissions."))

            date_from = commission.date_from
            date_to = commission.date_to

            # Clear previous lines
            if commission.commission_lines:
                commission.commission_lines.sudo().unlink()

            # Search real rental contracts from sale.order
            contracts = self.env['sale.order'].search([
                ('is_rental_contract', '=', True),
                ('contract_start_date', '<=', date_to),
                ('contract_end_date', '>=', date_from),
                ('state', 'in', ['sale', 'done'])
            ])

            lines = []
            total_comm = 0.0
            for c in contracts:
                lines.append((0, 0, {
                    'order_reference': c.name,
                    'order_id': c.id,
                    'contract_start_date': c.contract_start_date,
                    'contract_end_date': c.contract_end_date,
                    'duration_days': c.contract_duration_days,
                    'commission_per_day': c.contract_commission_per_day,
                    'commission_amount': c.contract_commission_amount,
                    'currency_id': c.currency_id.id,
                }))
                total_comm += c.contract_commission_amount

            commission.sudo().write({
                'commission_lines': lines,
                'total_commission': total_comm,
                'state': 'calculated' if lines else 'draft',
            })

        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_confirm(self):
        self.filtered(lambda c: c.state == 'calculated').write({'state': 'confirmed'})

    def action_set_to_draft(self):
        self.filtered(lambda c: c.state in ['calculated', 'confirmed']).write({'state': 'draft'})

    def action_cancel(self):
        self.filtered(lambda c: c.state not in ['paid', 'cancel']).write({'state': 'cancel'})

    def action_view_payslip(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'hr.payslip',
            'res_id': self.payslip_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def unlink(self):
        """Prevent deletion of confirmed or paid commissions."""
        if self.filtered(lambda c: c.state in ('confirmed', 'paid')):
            raise UserError(_('You cannot delete a confirmed or paid commission record.'))
        return super().unlink()


class ContractCommissionLine(models.Model):
    _name = 'contract.commission.line'
    _description = 'Rental Contract Commission Line'

    commission_id = fields.Many2one('contract.commission', string='Commission', required=True, ondelete='cascade')
    order_reference = fields.Char(string='Contract/Order Reference')
    order_id = fields.Many2one('sale.order', string='Sales/Rental Order')
    contract_start_date = fields.Date(string='Contract Start Date')
    contract_end_date = fields.Date(string='Contract End Date')
    duration_days = fields.Integer(string='Duration (Days)')
    commission_per_day = fields.Monetary(string='Commission Rate/Day', currency_field='currency_id')
    commission_amount = fields.Monetary(string='Commission Amount', currency_field='currency_id')
    currency_id = fields.Many2one('res.currency', string='Currency',
                                  related='commission_id.currency_id', store=True)


class IrSequence(models.Model):
    _inherit = 'ir.sequence'

    @api.model
    def _contract_commission_sequence_data(self):
        return {
            'name': 'Contract Commission Sequence',
            'code': 'contract.commission',
            'prefix': 'RCC/%(year)s/',
            'padding': 4,
            'company_id': self.env.company.id,
        }

    @api.model
    def create_missing_sequence(self):
        self.env['ir.sequence'].sudo().search([('code', '=', 'contract.commission')], limit=1) or \
        self.env['ir.sequence'].sudo().create(self._contract_commission_sequence_data())
