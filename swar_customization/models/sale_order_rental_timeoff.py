# -*- coding: utf-8 -*-
from odoo import models, api, _
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _check_rental_cleaner_availability(self):
        """
        For each rental order:
        - For each rental line whose product has an employee_id
        - Check:
            1) HR leave conflicts
            2) Other rental orders with the same employee overlapping
        Raise ValidationError if any conflict is found.
        """
        Leave = self.env['hr.leave']
        RentalOrder = self.env['sale.order']

        for order in self:
            if not getattr(order, 'is_rental_order', False):
                continue
            if not order.rental_start_date or not order.rental_return_date:
                continue

            for line in order.order_line:
                product = line.product_id
                employee = getattr(product, 'employee_id', False)
                if not employee:
                    continue

                start = order.rental_start_date
                end = order.rental_return_date

                on_leave = Leave.search_count([
                    ('employee_id', '=', employee.id),
                    ('state', '=', 'validate'),
                    ('date_from', '<=', end),
                    ('date_to', '>=', start),
                ])
                if on_leave:
                    raise ValidationError(
                        _("Cleaner %s is on leave during this period.") % employee.name
                    )

                overlapping = RentalOrder.search([
                    ('id', '!=', order.id),
                    ('is_rental_order', '=', True),
                    ('state', 'not in', ['cancel']),
                    ('rental_start_date', '<', end),
                    ('rental_return_date', '>', start),
                    ('order_line.product_id.employee_id', '=', employee.id),
                ])

                if overlapping:
                    raise ValidationError(
                        _("Cleaner %s is already assigned on overlapping orders: %s")
                        % (employee.name, ", ".join(overlapping.mapped('name')))
                    )

    @api.model
    def create(self, vals_list):
        """Ensure newly created rental orders respect time off."""
        orders = super().create(vals_list)
        for order in orders:
            if getattr(order, 'is_rental_order', False) and order.rental_start_date and order.rental_return_date:
                order._check_rental_cleaner_availability()
        return orders

    def write(self, vals):
        """
        When rental dates or lines are changed (e.g. via rental schedule/Gantt),
        re-check availability.
        """
        res = super().write(vals)

        relevant_fields = {'rental_start_date', 'rental_return_date', 'order_line'}
        if relevant_fields.intersection(vals.keys()):
            self._check_rental_cleaner_availability()

        return res

    def action_confirm(self):
        """
        Before confirming any order, ensure rental cleaners are available.
        This covers website orders, backend confirmations, etc.
        """
        for order in self:
            if getattr(order, 'is_rental_order', False):
                order._check_rental_cleaner_availability()

        return super().action_confirm()
