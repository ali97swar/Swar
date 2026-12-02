# -*- coding: utf-8 -*-
from odoo import models

class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    def _reconcile_payments(self, to_process, edit_mode=False):
        super()._reconcile_payments(to_process, edit_mode=edit_mode)

        for vals in to_process:
            pay   = vals.get("payment")
            lines = vals.get("to_reconcile")
            if pay and lines:
                self._send_payment_receipt_whatsapp(pay, lines)

    def _send_payment_receipt_whatsapp(self, payment, reconciled_lines):

        moves = reconciled_lines.mapped("move_id")
        invoices = moves.filtered(lambda m: m.move_type == "out_invoice" and m.state == "posted")
        paid_invoices = invoices.filtered(lambda m: m.payment_state == "paid")

        sos = paid_invoices.mapped("invoice_line_ids.sale_line_ids.order_id")
        is_rental = any(getattr(so, "is_rental_order", False) or getattr(so, "is_rental_contract", False) for so in sos)
        template_name = "payment_receipt_survey" if is_rental else "payment_receipt"


        payment.action_send_payment_whatsapp(template_name=template_name)
