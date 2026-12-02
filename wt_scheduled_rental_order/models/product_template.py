# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    employee_id = fields.Many2one('hr.employee', string="Employee")
    nationality_id = fields.Many2one('res.country', related='employee_id.country_id')
