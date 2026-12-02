from odoo import models, fields, api
from odoo.osv import expression


class ResPartner(models.Model):
    _inherit = 'res.partner'

    map_location = fields.Char(string='Map Location (Google Maps URL)')

    @api.model
    def name_search(self, name='', args=None, operator='ilike', limit=100):
        args = args or []
        # if user typed something, try both with and without spaces
        if name:
            name_no_space = name.replace(' ', '')
            # search either original or stripped version
            domain = ['|', ('name', operator, name), ('name', operator, name_no_space)]
            partners = self.search(domain + args, limit=limit)
            return partners.name_get()
        return super(ResPartner, self).name_search(name=name, args=args, operator=operator, limit=limit)
