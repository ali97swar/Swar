# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class CleanerChangeWizard(models.TransientModel):
    _name = 'swar.cleaner.change.wizard'
    _description = 'Change or substitute cleaner on rental orders'

    order_id = fields.Many2one(
        'sale.order',
        string='Rental Order',
        required=True,
        default=lambda self: self.env.context.get('default_order_id'),
        domain="[('is_rental_order', '=', True)]",
    )

    mode = fields.Selection(
        [
            ('change', 'Change Cleaner'),
            ('substitute', 'Substitute with Cleaner'),
        ],
        string='Operation',
        default='change',
        required=True,
    )

    target_order_id = fields.Many2one(
        'sale.order',
        string='Target Order',
        domain="[('is_rental_order', '=', True)]",
        help="Order whose cleaner line will be used as the substitute.",
    )

    source_line_id = fields.Many2one(
        'sale.order.line',
        string='Current Cleaner Line',
        required=True,
        domain="""
            [
                ('order_id', '=', order_id),
                ('product_id.employee_id', '!=', False),
                ('is_rental', '=', True)
            ]
        """,
        help="Rental cleaner line whose product (employee) you want to change.",
    )

    new_product_id = fields.Many2one(
        'product.product',
        string='New Cleaner Product',
        domain="[('employee_id', '!=', False), ('rent_ok', '=', True), ('employee_id.is_cleaner', '!=', False)]",
        help="New cleaner product (must have an employee assigned and be rental-enabled).",
    )

    substitute_line_id = fields.Many2one(
        'sale.order.line',
        string='Substitute From Line',
        domain="""
            [
                ('order_id', '=', target_order_id),
                ('product_id.employee_id', '!=', False),
                ('is_rental', '=', True),
                ('id', '!=', source_line_id)
            ]
        """,
        help="Rental cleaner line on the target order whose cleaner will be swapped with the selected line.",
    )

    @api.onchange('mode', 'order_id', 'target_order_id', 'source_line_id')
    def _onchange_mode_order_line(self):
        domain = {}

        if not self.order_id:
            self.source_line_id = False
            self.target_order_id = False
            self.substitute_line_id = False
            domain['source_line_id'] = [('id', '=', 0)]
            domain['substitute_line_id'] = [('id', '=', 0)]
            return {'domain': domain}

        source_domain = [
            ('order_id', '=', self.order_id.id),
            ('product_id.employee_id', '!=', False),
            ('is_rental', '=', True),
        ]
        domain['source_line_id'] = list(source_domain)

        if self.mode == 'change':
            self.target_order_id = False
            self.substitute_line_id = False
            domain['substitute_line_id'] = [('id', '=', 0)]
        else:
            if not self.target_order_id:
                self.substitute_line_id = False
                domain['substitute_line_id'] = [('id', '=', 0)]
            else:
                sub_domain = [
                    ('order_id', '=', self.target_order_id.id),
                    ('product_id.employee_id', '!=', False),
                    ('is_rental', '=', True),
                ]
                if self.target_order_id == self.order_id and self.source_line_id:
                    sub_domain.append(('id', '!=', self.source_line_id.id))
                domain['substitute_line_id'] = sub_domain

        return {'domain': domain}

    def _check_employee_availability(self, employee, order, exclude_orders=None):

        if not employee or not order.rental_start_date or not order.rental_return_date:
            return

        exclude_ids = [order.id]
        if exclude_orders:
            if hasattr(exclude_orders, 'ids'):
                exclude_ids += exclude_orders.ids
            else:
                exclude_ids += list(exclude_orders)

        on_leave = self.env['hr.leave'].search_count([
            ('employee_id', '=', employee.id),
            ('state', '=', 'validate'),
            ('date_from', '<=', order.rental_return_date),
            ('date_to', '>=', order.rental_start_date),
        ])
        if on_leave:
            raise ValidationError(_("Cleaner %s is on leave during this period.") % employee.name)

        overlapping = self.env['sale.order'].search([
            ('id', 'not in', exclude_ids),
            ('is_rental_order', '=', True),
            ('state', 'not in', ['cancel']),
            ('rental_start_date', '<', order.rental_return_date),
            ('rental_return_date', '>', order.rental_start_date),
            ('order_line.product_id.employee_id', '=', employee.id),
        ])

        if overlapping:
            raise ValidationError(
                _("Cleaner %s is already assigned on overlapping orders: %s")
                % (employee.name, ", ".join(overlapping.mapped('name')))
            )

    def _update_related_invoice_lines_product(self, so_line, old_product, new_product):
        if not so_line or not new_product:
            return

        self.env.cr.execute("""
            SELECT invoice_line_id
            FROM sale_order_line_invoice_rel
            WHERE order_line_id = %s
        """, (so_line.id,))
        rows = self.env.cr.fetchall()
        invoice_line_ids = [r[0] for r in rows]

        if not invoice_line_ids:
            return

        inv_lines = self.env['account.move.line'].sudo().browse(invoice_line_ids)

        if not inv_lines:
            return

        for line in inv_lines:
            move = line.move_id
            old_label = line.name or ''
            old_name = old_product.display_name or old_product.name or ''
            new_name = new_product.display_name or new_product.name or ''
            # new_name = so_line.display_name or new_product.name or ''

            line.write({
                'product_id': new_product.id,
                'name': new_name or old_label,
            })

            move.message_post(
                body=_(
                    "Cleaner on invoice line '%s' changed from %s to %s "
                    "(Sales Order %s, line '%s') by %s."
                ) % (
                         old_label,
                         old_name,
                         new_name,
                         so_line.order_id.name or '',
                         so_line.name or '',
                         self.env.user.name,
                     )
            )

    def action_apply(self):
        self.ensure_one()

        if not self.order_id or not self.source_line_id:
            raise ValidationError(_("Please select an order and a cleaner line."))

        order = self.order_id
        source_line = self.source_line_id

        if not getattr(order, 'is_rental_order', False):
            raise ValidationError(_("This operation is only allowed on rental orders."))

        if self.mode == 'change':
            if not self.new_product_id:
                raise ValidationError(_("Please select a new cleaner product."))

            if not self.new_product_id.rent_ok:
                raise ValidationError(_("The selected cleaner product must be rental-enabled (Can be Rented)."))

            new_employee = self.new_product_id.employee_id
            if not new_employee:
                raise ValidationError(_("The selected product has no employee assigned."))

            self._check_employee_availability(new_employee, order)

            old_product = source_line.product_id
            old_cleaner_name = old_product.display_name or ''
            line_name = source_line.name or ''
            new_cleaner_name = self.new_product_id.display_name or ''

            source_line.with_context(allow_cleaner_change_wizard=True).sudo().write({
                'product_id': self.new_product_id.id,
                'is_rental': True,
            })

            self._update_related_invoice_lines_product(source_line, old_product, self.new_product_id)

            order.message_post(
                body=_(
                    "Cleaner on line '%s' changed from %s to '%s' by %s."
                ) % (line_name, old_cleaner_name, new_cleaner_name, self.env.user.name)
            )

        elif self.mode == 'substitute':
            if not self.target_order_id:
                raise ValidationError(_("Please select a target order for substitution."))

            if not self.substitute_line_id:
                raise ValidationError(_("Please select the substitute cleaner line."))

            substitute_line = self.substitute_line_id
            target_order = substitute_line.order_id
            new_product = substitute_line.product_id
            new_employee = new_product.employee_id

            if not getattr(target_order, 'is_rental_order', False):
                raise ValidationError(_("The target order must be a rental order."))

            if not new_product.rent_ok:
                raise ValidationError(
                    _("The substitute cleaner must also be a rental product (Can be Rented).")
                )

            if not new_employee:
                raise ValidationError(_("The substitute line's product has no employee assigned."))

            old_product = source_line.product_id
            old_employee = old_product.employee_id

            self._check_employee_availability(new_employee, order, exclude_orders=target_order)
            if old_employee:
                self._check_employee_availability(old_employee, target_order, exclude_orders=order)

            src_line_name = source_line.name or ''
            sub_line_name = substitute_line.name or ''
            src_cleaner_name = source_line.product_id.display_name or ''
            sub_cleaner_name = substitute_line.product_id.display_name or ''

            source_line.with_context(allow_cleaner_change_wizard=True).sudo().write({
                'product_id': new_product.id,
                'is_rental': True,
            })
            substitute_line.with_context(allow_cleaner_change_wizard=True).sudo().write({
                'product_id': old_product.id,
                'is_rental': True,
            })

            self._update_related_invoice_lines_product(source_line, old_product, new_product)
            self._update_related_invoice_lines_product(substitute_line, new_product, old_product)

            order.message_post(
                body=_(
                    "Cleaners swapped between lines '%s' (%s) on order %s "
                    "and '%s' (%s) on order %s by %s."
                ) % (
                         src_line_name,
                         src_cleaner_name,
                         order.name,
                         sub_line_name,
                         sub_cleaner_name,
                         target_order.name,
                         self.env.user.name,
                     )
            )

            if target_order != order:
                target_order.message_post(
                    body=_(
                        "Cleaners swapped between lines '%s' (%s) on order %s "
                        "and '%s' (%s) on order %s by %s."
                    ) % (
                             sub_line_name,
                             sub_cleaner_name,
                             target_order.name,
                             src_line_name,
                             src_cleaner_name,
                             order.name,
                             self.env.user.name,
                         )
                )

        return {'type': 'ir.actions.act_window_close'}

