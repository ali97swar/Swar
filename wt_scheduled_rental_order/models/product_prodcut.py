# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ProductProduct(models.Model):
    _inherit = 'product.product'

    employee_id = fields.Many2one(related='product_tmpl_id.employee_id', readonly=True)
    nationality_id = fields.Many2one(related='product_tmpl_id.nationality_id', readonly=True)

    @api.model
    def _abbr_country(self, country):
        if not country:
            return ''
        name = (country.name or '').strip()
        code = (country.code or '').strip().upper()

        if name:
            parts = [p for p in name.replace('-', ' ').replace('_', ' ').split() if p]
            if len(parts) > 1:
                return ''.join(p[0].upper() for p in parts)
            return name[:2].upper()
        return code

    @api.depends_context('wizard_show_nationality')
    @api.depends(
        'display_name',
        'product_tmpl_id.employee_id',
        'product_tmpl_id.employee_id.name',
        'product_tmpl_id.employee_id.country_id',
        'product_tmpl_id.employee_id.country_id.name',
        'product_tmpl_id.employee_id.country_id.code',
    )
    def _compute_display_name(self):
        super()._compute_display_name()

        if not self.env.context.get('wizard_show_nationality'):
            return

        for rec in self:
            emp = rec.employee_id
            if not emp:
                continue

            abbr = rec._abbr_country(rec.nationality_id or emp.country_id)
            rec.display_name = f"{emp.name} - {abbr}" if abbr else emp.name