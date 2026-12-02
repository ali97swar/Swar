
from odoo import fields, models, api
from odoo.exceptions import UserError


class HRJob(models.Model):
    _inherit = 'hr.job'

    is_cleaner = fields.Boolean(string="Is Cleaner")
    is_driver = fields.Boolean(string="Is Driver")


    @api.onchange('is_cleaner', 'is_driver')
    def _check_is_cleaner_driver(self):
        if self.is_cleaner and self.is_driver:
            raise UserError('You cannot select more than one type. You should select one type only for the Job.')
