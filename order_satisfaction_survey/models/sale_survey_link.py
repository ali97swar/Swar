import uuid
from urllib.parse import urljoin
from odoo import api, fields, models


class SaleOrderSurveyLink(models.Model):
    _name = "sale.order.survey.link"
    _description = "Sale Order Survey Link"
    _order = "id desc"

    sale_order_id = fields.Many2one("sale.order", required=True, ondelete="cascade", index=True)
    survey_id = fields.Many2one("survey.survey", required=True, ondelete="cascade", index=True)
    user_input_id = fields.Many2one("survey.user_input", ondelete="set null", index=True)
    partner_id = fields.Many2one(related="sale_order_id.partner_id", store=True, index=True)

    short_token = fields.Char(default=lambda self: uuid.uuid4().hex, required=True, index=True, copy=False)
    public_short_url = fields.Char(compute="_compute_public_short_url", store=False)

    _sql_constraints = [
        ('so_survey_unique', 'unique(sale_order_id, survey_id)', 'Only one survey link is allowed per Sale Order for this survey.')
    ]

    @api.depends("short_token")
    def _compute_public_short_url(self):
        base = self.env["ir.config_parameter"].sudo().get_param("web.base.url") or ""
        for rec in self:
            rec.public_short_url = urljoin(base, f"/s/{rec.short_token}")

    def ensure_user_input(self):
        self.ensure_one()
        UI = self.env["survey.user_input"].sudo()

        if self.user_input_id:
            return self.user_input_id

        ui = UI.search([
            ("survey_id", "=", self.survey_id.id),
            ("sale_order_id", "=", self.sale_order_id.id),
        ], order="id desc", limit=1)

        if not ui:
            ui = UI.create({
                "survey_id": self.survey_id.id,
                "partner_id": self.sale_order_id.partner_id.id,
                "email": self.sale_order_id.partner_id.email or False,
                "sale_order_id": self.sale_order_id.id,
                "state": "new",
            })

        self.user_input_id = ui.id
        return ui
