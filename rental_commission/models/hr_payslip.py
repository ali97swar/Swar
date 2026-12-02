# -*- coding: utf-8 -*-

from odoo import models, fields, api, _, SUPERUSER_ID
import logging

_logger = logging.getLogger(__name__)


class HrPayroll(models.Model):
    _inherit = 'hr.payslip'

    # Existing field for Sales Commissions
    commission_ids = fields.Many2many(
        'sale.commission',
        'payslip_commission_rel',
        'payslip_id',
        'commission_id',
        string="Sales Commissions",
        domain="[('employee_id', '=', employee_id), ('state', '=', 'confirmed')]"
    )

    # New field for Contract Commissions
    contract_commission_ids = fields.Many2many(
        'contract.commission',
        'payslip_contract_commission_rel',
        'payslip_id',
        'contract_commission_id',
        string="Contract Commissions",
        domain="[('employee_id', '=', employee_id), ('state', '=', 'confirmed')]"
    )

    def action_view_commission(self):
        """Overrides the base method to provide a view for the relevant commission type."""
        self.ensure_one()

        # Prioritize showing Contract Commissions if present, otherwise show Sales Commissions
        if self.contract_commission_ids:
            return {
                'type': 'ir.actions.act_window',
                'name': _('Related Contract Commissions'),
                'res_model': 'contract.commission',
                'domain': [('id', 'in', self.contract_commission_ids.ids)],
                'view_mode': 'tree,form',
                'target': 'current',
            }
        else:
            return {
                'type': 'ir.actions.act_window',
                'name': _('Related Sales Commissions'),
                'res_model': 'sale.commission',
                'domain': [('id', 'in', self.commission_ids.ids)],
                'view_mode': 'tree,form',
                'target': 'current',
            }

    def _compute_input_line_ids(self):
        """
        Aggregates both Sales Commissions and Contract Commissions into the
        existing 'COMMISSION' input line for the payslip calculation.
        """
        super()._compute_input_line_ids()

        commission_input_type = self.env.ref('employee_sale_commission.hr_rule_input_commission',
                                             raise_if_not_found=False)

        if not commission_input_type:
            return

        for payslip in self:
            # 1. Calculate Sales Commission Total (Existing Logic)
            sales_commission_total = sum(payslip.commission_ids.mapped('total_commission'))

            # 2. Find and link confirmed Contract Commissions for the period (New Logic)
            contract_commissions = self.env['contract.commission'].search([
                ('employee_id', '=', payslip.employee_id.id),
                ('state', '=', 'confirmed'),
                ('date_from', '>=', payslip.date_from),
                ('date_to', '<=', payslip.date_to),
                ('payslip_id', '=', False),
            ])
            # Link the found commissions to the payslip
            payslip.contract_commission_ids = [(6, 0, contract_commissions.ids)]
            contract_commission_total = sum(payslip.contract_commission_ids.mapped('total_commission'))

            # 3. Aggregate Total Commission
            total_commission = sales_commission_total + contract_commission_total

            if total_commission:
                # Clean previous COMMISSION inputs
                payslip.input_line_ids = payslip.input_line_ids.filtered(lambda l: l.code != 'COMMISSION')

                # Create or update the COMMISSION input line with the aggregated total
                payslip.input_line_ids += self.env['hr.payslip.input'].new({
                    'name': 'Total Sales & Contract Commission',
                    'code': 'COMMISSION',
                    'amount': total_commission,
                    'input_type_id': commission_input_type.id,
                    'contract_id': payslip.contract_id.id,
                })

    def action_payslip_done(self):
        res = super().action_payslip_done()

        for payslip in self.sudo():

            # =====================================================
            # Sales Commission Logic (SAFE)
            # =====================================================
            SaleCommission = self.env.get('sale.commission')
            if SaleCommission:
                commissions = SaleCommission.search([
                    ('id', 'in', payslip.commission_ids.ids),
                    ('state', '=', 'confirmed'),
                    ('payslip_id', '=', False),
                ])
                commissions.write({
                    'state': 'paid',
                    'payslip_id': payslip.id,
                })

            # =====================================================
            # Contract Commission Logic (SAFE)
            # =====================================================
            ContractCommission = self.env.get('contract.commission')
            if ContractCommission:
                contract_commissions = ContractCommission.search([
                    ('id', 'in', payslip.contract_commission_ids.ids),
                    ('state', '=', 'confirmed'),
                    ('payslip_id', '=', False),
                ])

                contract_commissions.write({
                    'state': 'paid',
                    'payslip_id': payslip.id,
                })

                # Mark related rental contracts as paid
                contract_orders = contract_commissions.mapped('commission_lines.order_id')
                if contract_orders:
                    contract_orders.write({
                        'is_contract_commission_paid': True
                    })

        return res

    def action_payslip_cancel(self):
        res = super().action_payslip_cancel()
        self._unlink_commissions()
        return res

    def action_payslip_draft(self):
        res = super().action_payslip_draft()
        self._unlink_commissions()
        return res

    def _unlink_commissions(self):
        for payslip in self.sudo():

            # =====================================================
            # Sales Commission Logic (SAFE)
            # =====================================================
            SaleCommission = self.env.get('sale.commission')
            if SaleCommission:
                commissions = SaleCommission.search([
                    ('payslip_id', '=', payslip.id),
                    ('state', '=', 'paid'),
                ])
                commissions.write({
                    'state': 'confirmed',
                    'payslip_id': False
                })

            # =====================================================
            # Contract Commission Logic (SAFE)
            # =====================================================
            ContractCommission = self.env.get('contract.commission')
            if ContractCommission:
                contract_commissions = ContractCommission.search([
                    ('payslip_id', '=', payslip.id),
                    ('state', '=', 'paid'),
                ])
                contract_commissions.write({
                    'state': 'confirmed',
                    'payslip_id': False
                })

            # =====================================================
            # Contract Commission Logic (SAFE)
            # =====================================================
            ContractCommission = self.env.get('contract.commission')
            if ContractCommission:
                contract_commissions = ContractCommission.search([
                    ('payslip_id', '=', payslip.id),
                    ('state', '=', 'paid'),
                ])
                contract_commissions.write({
                    'state': 'confirmed',
                    'payslip_id': False
                })

                # Unmark related rental contracts as paid
                contract_orders = contract_commissions.mapped('commission_lines.order_id')
                if contract_orders:
                    contract_orders.write({
                        'is_contract_commission_paid': False
                    })
