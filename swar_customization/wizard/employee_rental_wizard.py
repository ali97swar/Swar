from odoo import fields, models
from collections import defaultdict
from datetime import datetime, time


class RentalEmployeeWizard(models.TransientModel):
    _name = 'rental.employee.wizard'
    _description = 'Rental Employee Wizard to get invoices from related sale orders'

    date = fields.Date(string="Date From", required=True)
    date_to = fields.Date(string="Date To", required=True)
    schedule = fields.Selection([
        ('dumistan', 'Dumistan'),
        ('qalali', 'Qalali'),
        ('jidali', 'Jid Ali'),
        ('karbabad', 'Karbabad'),
    ], string='Schedule')
    invoice_ids = fields.Many2many('account.move', readonly=True)
    skip_adv_related_to_inv = fields.Boolean(string="Skip Advances related to Invoices",
                                             help="This option if checked, it will skip the advance payments related to "
                                                  "invoices in the Invoices table.")

    def _get_all_rental_invoices(self):
        """
        Fetch all posted customer invoices whose related sale orders
        are marked is_rental_order=True and whose rental_start_date
        falls between self.date and self.date_to.
        """
        base_domain = [
            ('rental_start_date', '>=', f"{self.date} 00:00:00"),
            ('rental_start_date', '<=', f"{self.date_to} 23:59:59"),
            ('is_rental_order', '=', True),
        ]
        orders = self.env['sale.order'].search(base_domain)
        if not orders:
            return self.env['account.move']
        lines = orders.mapped('order_line')
        inv_lines = self.env['account.move.line'].search([
            ('sale_line_ids', 'in', lines.ids)
        ])
        return inv_lines.mapped('move_id').filtered(
            lambda m: m.state == 'posted' and m.move_type == 'out_invoice'
        )

    def get_so_invoices(self):
        all_invoices = self._get_all_rental_invoices()

        schedule_to_invoices = defaultdict(lambda: self.env['account.move'])
        for inv in all_invoices:
            related_orders = inv.invoice_line_ids.mapped('sale_line_ids.order_id')
            for so in related_orders:
                schedule_to_invoices[so.schedule] |= inv

        result_by_schedule = {}
        all_schedule_keys = dict(self._fields['schedule'].selection).keys()

        for sched in all_schedule_keys:
            if self.schedule and sched != self.schedule:
                continue

            invs = schedule_to_invoices.get(sched, self.env['account.move'])
            if not invs:
                continue

            rows = []
            total_amount = total_vat = total_advance = total_paid = total_residual = 0.0
            start_dt = datetime.combine(self.date, time.min)
            end_dt = datetime.combine(self.date_to, time.max)

            for inv in invs:
                related_orders = inv.invoice_line_ids.mapped('sale_line_ids.order_id').filtered(
                    lambda o: o.schedule == sched
                              and o.rental_start_date
                              and start_dt <= o.rental_start_date <= end_dt
                )
                order_refs = ', '.join(sorted(related_orders.mapped('name')))
                staff_names = ', '.join(sorted({
                    ol.product_id.employee_id.name
                    for o in related_orders for ol in o.order_line
                    if ol.product_id.employee_id
                }))

                advance_amt = sum(o.advance_payment_id.amount for o in related_orders if o.advance_payment_id)
                amount_total = round(inv.amount_total, 3)
                amount_tax = round(inv.amount_tax, 3)
                amount_paid = round(inv.amount_total - inv.amount_residual, 3)
                amount_residual = round(inv.amount_residual, 3)

                rows.append({
                    'name': inv.name or '-',
                    'order_ref': order_refs or '-',
                    'partner_name': inv.partner_id.name or '-',
                    'amount_total': amount_total,
                    'vat_amount': amount_tax,
                    'advance_payment': round(advance_amt, 3),
                    'amount_paid': amount_paid,
                    'amount_residual': amount_residual,
                    'employee_name': inv.rental_employee_id.name if inv.rental_employee_id else '-',
                    'staffs': staff_names or '-',
                })

                total_amount += amount_total
                total_vat += amount_tax
                total_advance += advance_amt
                total_paid += amount_paid
                total_residual += amount_residual

            result_by_schedule[sched] = {
                'invoices': rows,
                'total_amount': round(total_amount, 3),
                'total_vat': round(total_vat, 3),
                'total_advance': round(total_advance, 3),
                'total_paid': round(total_paid, 3),
                'amount_residual': round(total_residual, 3),
            }

        journals = defaultdict(lambda: {'invoice': 0.0, 'advance': 0.0, 'balance': 0.0})
        advance_payment_total = 0.0

        # Find “advance” payments posted in date range not yet reconciled to one of our invoices => For Payment Breakdown table
        included_invoice_ids = set(all_invoices.ids)
        Payment = self.env['account.payment'].sudo()
        adv_payments = Payment.search([
            ('state', '=', 'posted'),
            ('is_advance_payment', '=', True),
            ('date', '>=', self.date),
            ('date', '<=', self.date_to),
        ])
        for pay in adv_payments:
            invs_linked = pay.reconciled_invoice_ids.filtered(lambda m: m.move_type == 'out_invoice')
            # Skip if this advance payment is already in the table above 'All Invoices' table
            if set(invs_linked.ids) & included_invoice_ids and self.skip_adv_related_to_inv:
                continue
            # Otherwise, ensure at least one linked sale.order is a rental_order
            rental_invoices = invs_linked.mapped('invoice_line_ids.sale_line_ids.order_id').filtered(lambda o: o.is_rental_order)
            if not rental_invoices:
                # Also allow linking to a draft/confirm sale.order via advance_payment_id
                linked_order = self.env['sale.order'].search([
                    ('advance_payment_id', '=', pay.id),
                    ('is_rental_order', '=', True),
                ], limit=1)
                if not linked_order:
                    continue
            jn = pay.journal_id.name
            journals[jn]['advance'] += pay.amount
            advance_payment_total += pay.amount

        # All posted, non-advance payments in the range → “invoice” tally => For Payments Breakdown table
        payments_all = Payment.search([
            ('state', '=', 'posted'),
            ('is_advance_payment', '=', False),
            ('date', '>=', self.date),
            ('date', '<=', self.date_to),
        ])
        for pay in payments_all:
            invs = pay.reconciled_invoice_ids.filtered(
                lambda m: m.move_type == 'out_invoice'
            )
            # Only count it here if it does reconcile to one of the “All Invoices”:
            if not (set(invs.ids) & included_invoice_ids):
                continue
            jr = pay.journal_id.name
            journals[jr]['invoice'] += pay.amount

        # “Balance” payments: posted, non-advance, in range, reconcile to a rental invoice outside first table => For Payments Breakdown table
        for pay in payments_all:
            invs_linked = pay.reconciled_invoice_ids.filtered(lambda m: m.move_type == 'out_invoice')
            outside = set(invs_linked.ids) - included_invoice_ids
            if not outside:
                continue
            rental_invoices = invs_linked.mapped('invoice_line_ids.sale_line_ids.order_id').filtered(
                lambda o: o.is_rental_order)
            if not rental_invoices:
                continue
            jn = pay.journal_id.name
            journals[jn]['balance'] += pay.amount

        # 5) Totals by type across all journals
        sum_advance_all = sum(v['advance'] for v in journals.values())
        sum_invoice_all = sum(v['invoice'] for v in journals.values())
        sum_balance_all = sum(v['balance'] for v in journals.values())
        sum_all_types = sum_advance_all + sum_invoice_all + sum_balance_all

        return {
            'by_schedule': result_by_schedule,
            'journal_totals': dict(journals),
            'sum_advance_all': round(sum_advance_all, 3),
            'sum_invoice_all': round(sum_invoice_all, 3),
            'sum_balance_all': round(sum_balance_all, 3),
            'sum_all_types': round(sum_all_types, 3),
        }

    def print_rental_employee_xlsx_report(self):
        self.invoice_ids = self._get_all_rental_invoices()
        return self.env.ref("swar_customization.xlsx_rental_employee_report").report_action(self)

    def print_rental_employee_pdf_report(self):
        self.invoice_ids = self._get_all_rental_invoices()
        return self.env.ref("swar_customization.pdf_rental_employee_report_action").report_action(self)
