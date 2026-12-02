from odoo import models

class AccountMove(models.Model):
    _inherit = "account.move"

    def action_post(self):
        res = super().action_post()

        invoices_to_reconcile = self.filtered(lambda m:
            m.is_invoice(include_receipts=True)
            and m.state == 'posted'
            and m.line_ids.sale_line_ids
            and m.line_ids.sale_line_ids.mapped('order_id.advance_payment_id').filtered(lambda p: p.state == 'posted')
        )

        for invoice in invoices_to_reconcile:
            sale_order = invoice.line_ids.sale_line_ids.mapped('order_id')[0]
            payment = sale_order.advance_payment_id

            rec_lines = invoice.line_ids.filtered(lambda l:
                l.account_id.account_type == 'asset_receivable' and not l.reconciled
            )
            if not rec_lines:
                continue

            pay_lines = payment.move_id.line_ids.filtered(lambda l:
                l.account_id == rec_lines[0].account_id and not l.reconciled
            )
            if not pay_lines:
                continue

            (rec_lines | pay_lines).reconcile()

        return res
