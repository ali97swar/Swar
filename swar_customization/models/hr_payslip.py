from odoo import fields, models, api
from collections import defaultdict



class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    employee_overtime = fields.Float(string='Employee Overtime',compute='compute_employee_rental_overtime_hours')



    @api.depends('date_from', 'date_to', 'employee_id')
    def compute_employee_rental_overtime_hours(self):
        for rec in self:
            rec.employee_overtime = 0.0

            if not rec.employee_id or not rec.date_from or not rec.date_to:
                continue

            daily_hours = defaultdict(float)

            timesheet_records = self.env['account.analytic.line'].search([
                ('employee_id', '=', rec.employee_id.id),
                ('date', '>=', rec.date_from),
                ('date', '<=', rec.date_to)
            ])

            for line in timesheet_records:
                daily_hours[line.date] += line.unit_amount

            rental_overtime = sum(hours - 8 for hours in daily_hours.values() if hours > 8)
            rec.employee_overtime = rental_overtime
