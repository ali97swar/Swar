# -*- coding: utf-8 -*-
from odoo import models, _
from odoo.exceptions import UserError, ValidationError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_open_cleaner_change_wizard(self):
        """Open the cleaner change wizard for this rental order."""
        self.ensure_one()

        is_rental = bool(
            getattr(self, 'is_rental_contract', False)
            or getattr(self, 'is_rental_order', False)
        )

        if not is_rental:
            raise UserError(_("Cleaner change is only allowed on rental orders."))


        return {
            'name': 'Change Cleaner',
            'type': 'ir.actions.act_window',
            'res_model': 'swar.cleaner.change.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_order_id': self.id,
                'allow_cleaner_change_wizard': True,
            },
        }


# -*- coding: utf-8 -*-
from odoo import models, _, Command
from odoo.exceptions import UserError


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def write(self, vals):
        if self.env.context.get('allow_cleaner_change_wizard') and 'product_id' in vals:
            preserve_taxes = 'tax_id' not in vals

            taxes_by_line = {}
            if preserve_taxes:
                for line in self:
                    taxes_by_line[line.id] = line.tax_id.ids

            prev_flags = {line.id: getattr(line, 'product_updatable', False) for line in self}
            super(SaleOrderLine, self).write({'product_updatable': True})

            res = super(SaleOrderLine, self).write(vals)

            if preserve_taxes:
                for line in self:
                    old_tax_ids = taxes_by_line.get(line.id, [])
                    super(SaleOrderLine, line).write({'tax_id': [Command.set(old_tax_ids)]})

            lines_to_restore = self.filtered(lambda l: not prev_flags.get(l.id, True))
            if lines_to_restore:
                super(SaleOrderLine, lines_to_restore).write({'product_updatable': False})

            return res

        return super(SaleOrderLine, self).write(vals)
