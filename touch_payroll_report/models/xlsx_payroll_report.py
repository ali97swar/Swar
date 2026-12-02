from odoo import models, api


class order_report_xlsx(models.AbstractModel):
    _inherit = 'report.report_xlsx.abstract'
    _name = 'report.touch_payroll_report.excel_payroll_report'

    def generate_xlsx_report(self, workbook, data, wizard):
        rule_dict = {}
        total_dict = {}
        language = self.env.lang

        for doc in wizard.payroll_ids:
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

        worksheet = workbook.add_worksheet("Payroll Report")
        content_format = workbook.add_format({
            'font_size': 12,
            'font': 'Arial',
            'border': 1,
            'align': 'center',
            'valign': 'vcenter'
        })
        header_format = workbook.add_format({
            'bold': True,
            'border': 1,
            'bg_color': '#247291',
            'align': 'center',
            'valign': 'vcenter',
            'font_color': '#eef2e2',
            'font_size': 12,
        })
        sub_header_format = workbook.add_format({
            'bold': True,
            'border': 1,
            'bg_color': '#f8da5b',
            'align': 'center',
            'valign': 'vcenter',
            'font_color': '#247291',
            'font_size': 10,
        })

        worksheet.set_column('A:A', 5)
        worksheet.set_column('B:M', 15)
        worksheet.set_column('G:N', 25)
        worksheet.set_row(0, 30)
        worksheet.set_row(1, 20)
        worksheet.write(0, 0, 'No#', header_format)
        worksheet.write(0, 1, 'Payslip Ref', header_format)
        worksheet.write(0,2, 'Employee', header_format)
        worksheet.write(0,3, 'Designation', header_format)
        worksheet.write(0,4, 'Period', header_format)
        all_headers = {
            'ar_001': ['الرقم', 'كشف الراتب', 'الموظف', 'الوظيفة', 'الفترة'],
            'en_US': ['No#', 'Payslip Ref', 'Employee', 'Designation', 'Period']
        }
        total_label = {
            'ar_001': 'الاجمالى',
            'en_US': 'Total'
        }

        headers = all_headers[language]
        col = 5

        for rule_name in sorted_rule_dict.keys():
            worksheet.write(0, col, rule_name, sub_header_format)
            col += 1

        row = 1
        sequence = 1

        for doc in wizard.payroll_ids:
            worksheet.write(row, 0, sequence, content_format)
            worksheet.write(row, 1, doc.number, content_format)
            worksheet.write(row, 2, doc.employee_id.name, content_format)
            worksheet.write(row, 3, doc.employee_id.job_id.name, content_format)
            worksheet.write(row, 4, f"{doc.date_from} to {doc.date_to}", content_format)

            col = 5
            for rule_name in sorted_rule_dict.keys():
                amount = sum(line.total for line in doc.line_ids if line.salary_rule_id.name == rule_name)
                worksheet.write(row, col, amount, content_format)
                col += 1

            sequence += 1
            row += 1

        worksheet.merge_range(row, 0, row, 4, total_label[language], header_format)
        col = 5
        for rule_name in sorted_rule_dict.keys():
            worksheet.write(row, col, total_dict.get(rule_name, 0.0), content_format)
            col += 1

        worksheet.set_column(0, col, 15)



