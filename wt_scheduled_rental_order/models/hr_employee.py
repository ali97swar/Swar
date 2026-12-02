from odoo import fields, models

class HREmployee(models.Model):
    _inherit = 'hr.employee'

    schedule = fields.Selection([
        ('dumistan', 'Dumistan'),
        ('qalali', 'Qalali'),
        ('jidali', 'Jid Ali'),
        ('karbabad', 'Karbabad'),
    ], string="Schedule")

    is_driver = fields.Boolean(related="job_id.is_driver", string='Is Driver')
    is_cleaner = fields.Boolean(related="job_id.is_cleaner", string='Is Cleaner')
