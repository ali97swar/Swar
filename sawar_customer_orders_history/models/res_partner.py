from odoo import models, fields, api
from odoo.osv import expression
from datetime import date
from odoo.tools import safe_eval

class ResPartner(models.Model):
    _inherit = "res.partner"

    # --- Currency ---

    company_currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        string="Currency",
        readonly=True,
    )

    # --- Calculated Count / Amount Fields ---

    sale_order_count_custom = fields.Integer(
        string="Orders",
        compute="_compute_history_counts",
        store=True,
        help="The number of Sales Orders related to this contact.",
    )

    invoice_count_custom = fields.Integer(
        string="Invoices",
        compute="_compute_history_counts",
        store=True,
        help="The number of Customer Invoices/Refunds related to this contact.",
    )

    total_due_amount = fields.Monetary(
        string="Total Due",
        compute="_compute_history_counts",
        store=True,
        currency_field="company_currency_id",
        help="The total outstanding amount from customer invoices/refunds for this contact.",
    )

    # --- One2many Fields for Detailed History List ---

    history_sale_order_ids = fields.One2many(
        "sale.order",
        "partner_id",
        string="Sales Order History",
        help="All Sales Orders related to this contact.",
    )

    history_invoice_ids = fields.One2many(
        "account.move",
        "partner_id",
        string="Invoice History",
        domain=[("move_type", "in", ("out_invoice", "out_refund"))],
        help="All Customer Invoices and Refunds related to this contact.",
    )
    rental_contract_count = fields.Integer(string='Active Rental Contracts', compute='_compute_rental_stats')
    rental_visits_total = fields.Integer(string='Rental Visits (Total)', compute='_compute_rental_stats')
    rental_visits_done = fields.Integer(string='Rental Visits (Completed)', compute='_compute_rental_stats')
    rental_visits_remaining = fields.Integer(string='Rental Visits (Remaining)', compute='_compute_rental_stats')
    rental_order_ids = fields.Many2many(
        'sale.order',
        string='Rental Orders',
        compute='_compute_rental_stats',
        help='All rental orders (contracts and occurrences) related to this partner'
    )
    rental_order_dates = fields.Char(string='Rental Dates (summary)', compute='_compute_rental_stats')

    @api.depends('sale_order_ids.state')
    def _compute_rental_stats(self):
        SaleOrder = self.env['sale.order']
        today = fields.Date.today()

        for partner in self:
            domain = [
                ('partner_id', '=', partner.id),
                ('is_rental_contract', '=', True),
                ('state', '!=', 'cancel'),
            ]

            data = SaleOrder.read_group(
                domain=domain,
                fields=['__count'],
                groupby=[]
            )

            total = data[0]['__count'] if data else 0

            done = SaleOrder.search_count(domain + [
                ('rental_start_date', '<', today),
            ])

            partner.rental_contract_count = total
            partner.rental_visits_total = total
            partner.rental_visits_done = done
            partner.rental_visits_remaining = max(total - done, 0)

            partner.rental_order_ids = SaleOrder.browse()

    # --- Computation Method ---

    @api.depends(
        "history_sale_order_ids",
        "history_invoice_ids",
        "history_invoice_ids.amount_residual_signed",
    )
    def _compute_history_counts(self):
        """
        Compute:
        - sale_order_count_custom: number of related SOs
        - invoice_count_custom: number of related customer invoices/refunds
        - total_due_amount: sum of amount_residual_signed of these moves (outstanding)
        The computation is done at commercial partner level and applied to each contact.
        """
        SaleOrder = self.env["sale.order"]
        AccountMove = self.env["account.move"]

        for partner in self:
            commercial_partner = partner.commercial_partner_id

            # Domain to include the commercial partner *and* all of its children
            partner_domain = expression.OR(
                [
                    [("partner_id", "=", commercial_partner.id)],
                    [("partner_id.commercial_partner_id", "=", commercial_partner.id)],
                ]
            )

            # --- 1. Sales Order Count ---
            order_domain = partner_domain
            orders = SaleOrder.search(order_domain)
            partner.sale_order_count_custom = len(orders)

            # --- 2. Invoice Count & Due Amount ---
            invoice_domain = expression.AND(
                [
                    partner_domain,
                    [("move_type", "in", ("out_invoice", "out_refund"))],
                ]
            )

            invoices = AccountMove.search(invoice_domain)
            partner.invoice_count_custom = len(invoices)

            # Total due amount in company currency (outstanding)
            partner.total_due_amount = sum(
                invoices.mapped("amount_residual_signed")
            )

