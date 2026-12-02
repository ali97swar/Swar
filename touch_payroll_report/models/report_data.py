# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError


class PayrollReport(models.AbstractModel):
    _name = 'report.touch_payroll_report.report_payroll_pdf'

    @api.model
    def _get_report_values(self, docids, data=None):
        payslips = self.env['hr.payslip'].browse(data['payslip_ids'])
        rule_dict = {}
        total_dict = {}
        language = self.env.lang

        for doc in payslips:
            for line in doc.line_ids:
                if line.salary_rule_id.appear_in_payroll_report:
                    rule_name = line.with_context(lang=language).salary_rule_id.name
                    if rule_name not in rule_dict:
                        rule_dict[rule_name] = {
                            'lines': [],
                            'sequence': line.salary_rule_id.sequence
                        }
                    rule_dict[rule_name]['lines'].append(line)

                    if rule_name not in total_dict:
                        total_dict[rule_name] = 0.0
                    total_dict[rule_name] += line.amount

        sorted_rule_dict = dict(
            sorted(
                rule_dict.items(),
                key=lambda item: (item[1]['sequence'], item[0] != 'NET')
            )
        )

        return {
            'doc_ids': docids,
            'docs': payslips,
            'doc_model': 'hr.payslip',
            'rule_dict': sorted_rule_dict,
            'total_dict': total_dict,
            'date_from': data['date_from'],
            'date_to': data['date_to'],
        }