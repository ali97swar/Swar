# -*- coding: utf-8 -*-
from odoo import models


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    def _reconcile_after_done(self):
        """
        Extend the post-processing of payment transactions:

        - Let the standard logic run first (super()) so sale/invoice logic remains intact.
        - Then handle our *online appointment* sale orders:
          * confirm the order if still draft/sent
          * mark our custom payment state as 'paid'
          * consume held slots for the corresponding session
        """
        # 1) Run the normal reconciliation logic from other modules (payment_sale, account, ...)
        super()._reconcile_after_done()

        Hold = self.env['online.appointment.slot.hold'].sudo()

        for tx in self:
            # We expect sale_order_ids to be defined by payment_sale / payment_link
            sale_orders = tx.sale_order_ids

            # Filter only orders that belong to the online appointment flow
            online_orders = sale_orders.filtered(
                lambda o: o.online_appointment_payment_required
                          and o.online_appointment_payment_state != 'paid'
            )
            if not online_orders:
                continue

            for order in online_orders.sudo():
                # 2) Confirm the sale order if still quotation
                if order.state in ('draft', 'sent'):
                    order.action_confirm()

                # 3) Consume holds tied to this order's session (if any)
                if order.online_appointment_session_id:
                    Hold.consume_for_session(order.online_appointment_session_id, order)

                # 4) Mark our custom payment state as done
                order.online_appointment_payment_state = 'paid'
