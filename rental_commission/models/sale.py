# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from datetime import timedelta


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    is_rental_contract = fields.Boolean(
        string="Is Rental Contract",
        default=False,
        help="Mark this order as a rental contract to apply contract-based commission."
    )
    contract_start_date = fields.Date(string="Contract Start Date")
    contract_end_date = fields.Date(string="Contract End Date")

    contract_duration_days = fields.Integer(
        string="Duration (Days)",
        compute='_compute_contract_duration_and_commission',
        store=True,
        help="The duration of the rental contract in days (inclusive)."
    )

    contract_commission_per_day = fields.Monetary(
        string="Commission/Day (BHD)",
        default=2.0,
        readonly=True,
        currency_field='currency_id',
    )

    contract_commission_amount = fields.Monetary(
        string="Contract Commission Amount",
        compute='_compute_contract_duration_and_commission',
        store=True,
        currency_field='currency_id',
        help="Calculated commission: only for new customers and capped at the first 30 days."
    )

    is_contract_commission_paid = fields.Boolean(
        string="Contract Commission Paid",
        default=False,
        readonly=True,
        help="Indicates if the contract commission has been processed."
    )

    @api.depends('contract_start_date', 'contract_end_date', 'contract_commission_per_day', 'is_rental_contract',
                 'partner_id')
    def _compute_contract_duration_and_commission(self):
        for order in self:
            duration = 0
            commission = 0.0

            if order.is_rental_contract and order.contract_start_date and order.contract_end_date and order.partner_id:
                # Handle Virtual Records (NewId) for wizards
                order_id = order._origin.id if hasattr(order, '_origin') else order.id

                # 1. Check if Customer is New
                # We search for confirmed sales for this partner excluding the current order
                domain = [
                    ('partner_id', '=', order.partner_id.id),
                    ('state', 'in', ['sale', 'done'])
                ]
                if order_id and isinstance(order_id, int):
                    domain.append(('id', '!=', order_id))

                previous_orders_count = self.env['sale.order'].search_count(domain)
                is_new_customer = (previous_orders_count == 0)

                if is_new_customer and order.contract_end_date >= order.contract_start_date:
                    # Calculate total actual duration
                    actual_duration = (order.contract_end_date - order.contract_start_date).days + 1

                    # 2. Limit to First Month (30 Days)
                    commissionable_days = min(actual_duration, 30)

                    duration = actual_duration
                    commission = commissionable_days * (order.contract_commission_per_day or 2.0)
                else:
                    # If not a new customer or dates are invalid
                    if order.contract_end_date >= order.contract_start_date:
                        duration = (order.contract_end_date - order.contract_start_date).days + 1
                    commission = 0.0

            order.contract_duration_days = duration
            order.contract_commission_amount = commission

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('rental_start_date') and vals.get('rental_return_date'):
                vals['contract_start_date'] = vals.get('rental_start_date')
                vals['contract_end_date'] = vals.get('rental_return_date')
                vals['is_rental_contract'] = True
        return super(SaleOrder, self).create(vals_list)

    def write(self, vals):
        # Update contract fields automatically if rental dates change
        if 'rental_start_date' in vals or 'rental_return_date' in vals:
            vals['is_rental_contract'] = True
            if 'rental_start_date' in vals:
                vals['contract_start_date'] = vals['rental_start_date']
            if 'rental_return_date' in vals:
                vals['contract_end_date'] = vals['rental_return_date']
        return super(SaleOrder, self).write(vals)