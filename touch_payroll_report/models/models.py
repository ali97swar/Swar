# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError


class PayrollReportWizard(models.TransientModel):
    _name = 'payroll.report.wizard'

    date_from = fields.Date()
    date_to = fields.Date()
    period = fields.Char(compute='compute_payroll_period')
    category_ids = fields.Many2many('hr.salary.rule.category')
    payroll_ids = fields.Many2many('hr.payslip')
    structure_id = fields.Many2one('hr.payroll.structure')

    @api.depends('date_from', 'date_to')
    def compute_payroll_period(self):
        for rec in self:
            if rec.date_from and rec.date_to:
                rec.period = f"{rec.date_from} To {rec.date_to}"
            else:
                rec.period = ''

    @api.constrains('date_from', 'date_to')
    def check_date(self):
        for rec in self:
            if rec.date_to and rec.date_from:
                if rec.date_from >= rec.date_to:
                    raise ValidationError("To date must be greater than from date")

    def generate_excel_payroll_report(self):
        domain = []
        if self.date_from and self.date_to:
            domain += [('date_from', '>=', self.date_from), ('date_to', '<=', self.date_to)]
        if self.structure_id:
            domain += [('struct_id', '=', self.structure_id.id)]
        self.payroll_ids = self.env['hr.payslip'].search(domain)
        return self.env.ref("touch_payroll_report.xlsx_payroll_report").report_action(self)

    def generate_pdf_payroll_report(self):
        domain = []
        if self.date_from and self.date_to:
            domain += [('date_from', '>=', self.date_from), ('date_to', '<=', self.date_to)]
        if self.structure_id:
            domain += [('struct_id', '=', self.structure_id.id)]
        payslip_ids = self.env['hr.payslip'].search(domain).ids
        data = {'data': self.read()[0], 'payslip_ids': payslip_ids, 'date_from':self.date_from, 'date_to':self.date_to}
        return self.env.ref("touch_payroll_report.action_report_payroll_pdf").report_action(None, data=data)



class HrSalaryRule(models.Model):
    _inherit = 'hr.salary.rule'

    appear_in_payroll_report = fields.Boolean()