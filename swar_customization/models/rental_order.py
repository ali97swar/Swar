# -*- coding: utf-8 -*-
import re

from odoo import api, fields, models

class SaleRentalSchedule(models.Model):
    _inherit = 'sale.rental.schedule'

    partner_name_nospace = fields.Char(
        string='Partner Name (no spaces)',
        compute='_compute_partner_name_nospace',
       # store=True,           # IMPORTANT: creates the DB column
        index=True,
        search='_search_partner_name_nospace',
    )
    partner_phone_nospace = fields.Char(
        string='Partner Phone (normalized)',
        compute='_compute_partner_phone_nospace',
      #  store=True,  # REQUIRED for Gantt
        index=True,
        
    )

    @api.depends('partner_id.phone', 'partner_id.mobile')
    def _compute_partner_phone_nospace(self):
        for rec in self:
            phone = rec.partner_id.phone or rec.partner_id.mobile or ''
            # keep digits only (remove spaces, +, -, etc.)
            rec.partner_phone_nospace = re.sub(r'\D', '', phone)

    @api.depends('partner_id.name')
    def _compute_partner_name_nospace(self):
        """Store a lowercase, whitespace-removed version of partner name."""
        for rec in self:
            name = rec.partner_id.name or ''
            # remove ALL whitespace and lowercase for consistent searching
            rec.partner_name_nospace = ''.join(name.split()).lower()

    @api.model
    def _search_partner_name_nospace(self, operator, value):
        """
        SQL-backed search for efficiency on large partner tables.
        Returns a domain on partner_id.
        """
        if value is None or (isinstance(value, str) and not value.strip()):
            return []

        normalized = ''.join(str(value).split()).lower()
        pattern = f'%{normalized}%'
        cr = self.env.cr
        # Use parameterized SQL to avoid injection
        cr.execute(
            "SELECT id FROM res_partner WHERE replace(lower(name), ' ', '') LIKE %s",
            (pattern,)
        )
        partner_ids = [r[0] for r in cr.fetchall()]
        if not partner_ids:
            # return a domain that yields no results
            return [('partner_id', '=', 0)]
        return [('partner_id', 'in', partner_ids)]
