from odoo import models, api


class rental_employee_report(models.AbstractModel):
    _inherit = 'report.report_xlsx.abstract'
    _name = 'report.swar_customization.xlsx_rental_employees_invoices_report'

    @api.model
    def generate_xlsx_report(self, workbook, data, wizard):
        content = workbook.add_format({
            'font_size': 8, 'font': 'Arial', 'border': 1,
            'align': 'center', 'valign': 'vcenter', 'text_wrap': True,
        })
        format_header = workbook.add_format({
            'bold': True, 'border': 1, 'bg_color': '#008080',
            'align': 'center', 'valign': 'vcenter',
            'font_color': '#F8F8FF', 'font_size': 9, 'text_wrap': True,
        })
        format_merged_1 = workbook.add_format({
            'bg_color': '#c0c0c0', 'border': 1,
            'font_size': 10, 'font': 'Arial',
            'align': 'center', 'valign': 'vcenter',
        })
        employee_format = workbook.add_format({
            'font_size': 10, 'font': 'Arial', 'border': 1,
            'align': 'center', 'valign': 'vcenter', 'bg_color': '#a9d18e',
        })
        other_format = workbook.add_format({
            'font_size': 10, 'font': 'Arial', 'border': 1,
            'align': 'center', 'valign': 'vcenter', 'bg_color': '#ffffff',
        })
        date_format = workbook.add_format({
            'num_format': 'yyyy-mm-dd', 'align': 'center',
            'valign': 'vcenter', 'bg_color': '#ffd966', 'border': 1,
        })
        general_format = workbook.add_format({
            'align': 'center', 'valign': 'vcenter', 'bg_color': '#ffd966', 'border': 1,
        })

        all_data = wizard.get_so_invoices()
        by_schedule = all_data['by_schedule']
        journal_totals = all_data['journal_totals']
        sum_advance_all = all_data['sum_advance_all']
        sum_invoice_all = all_data['sum_invoice_all']
        sum_balance_all = all_data['sum_balance_all']
        sum_all_types = all_data['sum_all_types']

        worksheet = workbook.add_worksheet('Rental Invoices')
        row, col = 0, 0

        worksheet.set_column('A:A', 5)
        worksheet.set_column('B:C', 15)
        worksheet.set_column('D:D', 20)
        worksheet.set_column('E:H', 18)
        worksheet.set_column('I:I', 25)
        worksheet.set_column('J:J', 35)
        worksheet.set_column('K:K', 25)
        worksheet.set_row(0, 25)
        worksheet.set_row(2, 25)

        worksheet.write(0, 1, "Date From", format_header)
        worksheet.write(0, 2, wizard.date, date_format)
        worksheet.write(0, 4, "Date To", format_header)
        worksheet.write(0, 5, wizard.date_to, date_format)

        row += 1
        worksheet.merge_range('B3:C3', "Schedule", format_header)
        worksheet.merge_range(
            'D3:E3',
            dict(self.env['rental.employee.wizard']._fields['schedule'].selection)
            .get(wizard.schedule, ''),
            date_format
        )

        row = 4
        schedule_selection = dict(self.env['rental.employee.wizard']._fields['schedule'].selection)

        for sched_code, sched_data in by_schedule.items():
            schedule_name = schedule_selection.get(sched_code, sched_code)
            worksheet.write(row, col + 1, schedule_name, general_format)
            row += 1

            worksheet.write(row, col, "#", format_header)
            worksheet.write(row, col + 1, "Invoice #", format_header)
            worksheet.write(row, col + 2, "Order ref #", format_header)
            worksheet.write(row, col + 3, "Customer", format_header)
            worksheet.write(row, col + 4, "Amount Total", format_header)
            worksheet.write(row, col + 5, "VAT Amount", format_header)
            worksheet.write(row, col + 6, "Advance Payment", format_header)
            worksheet.write(row, col + 7, "Amount Paid", format_header)
            worksheet.write(row, col + 8, "Amount Due", format_header)
            worksheet.write(row, col + 9, "Employee", format_header)
            worksheet.write(row, col + 10, "Staff Name(s)", format_header)
            row += 1

            line_no = 1
            sum_amount_total = 0.0
            sum_amount_residual = 0.0

            for inv in sched_data['invoices']:
                worksheet.write(row, col, line_no, content)
                worksheet.write(row, col + 1, inv['name'], format_merged_1)
                worksheet.write(row, col + 2, inv['order_ref'], format_merged_1)
                worksheet.write(row, col + 3, inv['partner_name'], format_merged_1)
                worksheet.write(row, col + 4, inv['amount_total'], other_format)
                worksheet.write(row, col + 5, inv['vat_amount'], other_format)
                worksheet.write(row, col + 6, inv['advance_payment'], other_format)
                worksheet.write(row, col + 7, inv['amount_paid'], other_format)
                worksheet.write(row, col + 8, inv['amount_residual'], other_format)
                worksheet.write(row, col + 9, inv['employee_name'], employee_format)
                worksheet.write(row, col + 10, inv['staffs'], employee_format)

                sum_amount_total += inv['amount_total']
                sum_amount_residual += inv['amount_residual']
                line_no += 1
                row += 1

            # worksheet.write(row, col, "", format_header)
            worksheet.write(row, col + 1, "Total", format_header)
            worksheet.write(row, col + 2, "", format_header)
            worksheet.write(row, col + 3, "", format_header)
            worksheet.write(row, col + 4, sched_data['total_amount'], format_header)
            worksheet.write(row, col + 5, sched_data['total_vat'], format_header)
            worksheet.write(row, col + 6, sched_data['total_advance'], format_header)
            worksheet.write(row, col + 7, sched_data['total_paid'], format_header)
            worksheet.write(row, col + 8, sched_data['amount_residual'], format_header)
            worksheet.write(row, col + 9, "", format_header)
            worksheet.write(row, col + 10, "", format_header)
            # worksheet.write(row, col + 11, "", format_header)
            row += 2

        total_orders_count = sum(len(sched_data['invoices']) for sched_data in by_schedule.values())
        total_vat_all = sum(sched_data['total_vat'] for sched_data in by_schedule.values())
        total_amount_all = sum(sched_data['total_amount'] for sched_data in by_schedule.values())

        worksheet.write(row, col + 1, "Total Orders", format_header)
        worksheet.write(row, col + 2, total_orders_count, general_format)
        row += 1

        worksheet.write(row, col + 1, "Total VAT", format_header)
        worksheet.write(row, col + 2, total_vat_all, general_format)
        row += 1

        worksheet.write(row, col + 1, "Amount Total", format_header)
        worksheet.write(row, col + 2, total_amount_all, general_format)
        row += 2

        worksheet.merge_range(row, 1, row, 2, "Payments Breakdown", format_header)
        row += 1

        worksheet.write(row, col + 1, "Journal", format_header)
        worksheet.write(row, col + 2, "Advance Payments", format_header)
        worksheet.write(row, col + 3, "Invoice Payments", format_header)
        worksheet.write(row, col + 4, "Balance Payments", format_header)
        worksheet.write(row, col + 5, "Total", format_header)
        row += 1

        for journal_name, totals in journal_totals.items():
            adv_val = totals.get('advance', 0.0)
            inv_val = totals.get('invoice', 0.0)
            bal_val = totals.get('balance', 0.0)
            total_val = round(adv_val + inv_val + bal_val, 3)

            worksheet.write(row, col + 1, journal_name, employee_format)
            worksheet.write(row, col + 2, adv_val, employee_format)
            worksheet.write(row, col + 3, inv_val, employee_format)
            worksheet.write(row, col + 4, bal_val, employee_format)
            worksheet.write(row, col + 5, total_val, employee_format)
            row += 1

        worksheet.write(row, col + 1, "Total", format_header)
        worksheet.write(row, col + 2, sum_advance_all, format_header)
        worksheet.write(row, col + 3, sum_invoice_all, format_header)
        worksheet.write(row, col + 4, sum_balance_all, format_header)
        worksheet.write(row, col + 5, sum_all_types, format_header)
        row += 1
