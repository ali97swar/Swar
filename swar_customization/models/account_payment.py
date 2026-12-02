from odoo import fields, models, api, _
from odoo.exceptions import ValidationError


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    is_advance_payment = fields.Boolean(string="Is Advance Payment?", copy=False)

    has_invoice_link = fields.Boolean(
        string="Linked to Invoice/Bill",
        compute='_compute_has_invoice_link',
        store=True,
        index=True,
        help="True if this payment is reconciled to at least one customer invoice or vendor bill."
    )
    linked_sale_ids = fields.Many2many(
        comodel_name='sale.order',
        relation='sale_order_account_payment_rel',  # same join table
        column1='payment_id',  # swapped compared to sale.order
        column2='sale_id',
        string='Linked Sale Orders',
        copy=False,
    )

    @api.depends('move_id.line_ids.matched_debit_ids', 'move_id.line_ids.matched_credit_ids')
    def _compute_has_invoice_link(self):
        """
        Reuse Odoo's own compute: if reconciled_invoice_ids (computed) is non-empty, then True.
        We depend on the same triggers, so reading it will compute it when needed.
        """
        for p in self:
            p.has_invoice_link = bool(p.reconciled_invoice_ids)