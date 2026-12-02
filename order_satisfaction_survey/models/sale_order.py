from urllib.parse import urljoin

from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    survey_link_ids = fields.One2many("sale.order.survey.link", "sale_order_id", string="Survey Links")
    survey_public_short_url = fields.Char(string="Survey Short URL", compute="_compute_survey_link", store=True)
    survey_direct_url = fields.Char(string="Survey Direct URL", compute="_compute_survey_urls", store=True)

    survey_link_count = fields.Integer(string="Survey Links", compute="_compute_survey_counts")
    survey_user_input_count = fields.Integer(string="Survey Participation's", compute="_compute_survey_counts")

    @api.depends("survey_link_ids", "survey_link_ids.user_input_id")
    def _compute_survey_urls(self):
        base = self.env["ir.config_parameter"].sudo().get_param("web.base.url") or ""
        for so in self:
            direct = False
            link = so.survey_link_ids[:1]
            if link and link.user_input_id:
                ui = link.user_input_id
                direct = urljoin(base, f"/survey/start/{ui.survey_id.access_token}?answer_token={ui.access_token}")
            so.survey_direct_url = direct

    @api.depends("survey_link_ids", "survey_link_ids.public_short_url")
    def _compute_survey_link(self):
        for so in self:
            so.survey_public_short_url = (so.survey_link_ids[:1].public_short_url) if so.survey_link_ids else False

    @api.depends("survey_link_ids", "survey_link_ids.user_input_id")
    def _compute_survey_counts(self):
        UserInput = self.env["survey.user_input"].sudo()
        for so in self:
            so.survey_link_count = len(so.survey_link_ids)
            so.survey_user_input_count = UserInput.search_count([("sale_order_id", "=", so.id)])

    def action_confirm(self):
        res = super().action_confirm()
        self._ensure_rental_survey_links()
        return res

    def _ensure_rental_survey_links(self):
        Link = self.env["sale.order.survey.link"].sudo()
        survey = self.env.ref("order_satisfaction_survey.survey_customer_satisfaction", raise_if_not_found=False)
        if not survey:
            return
        for so in self:
            if not so.is_rental_order:
                continue
            link = Link.search([("sale_order_id", "=", so.id), ("survey_id", "=", survey.id)], limit=1)
            if not link:
                link = Link.create({"sale_order_id": so.id, "survey_id": survey.id})
            link.ensure_user_input()

    def action_open_survey_links(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Survey Links",
            "res_model": "sale.order.survey.link",
            "view_mode": "tree,form",
            "domain": [("sale_order_id", "=", self.id)],
            "context": {"default_sale_order_id": self.id},
        }

    def action_open_survey_participations(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Survey Participation's",
            "res_model": "survey.user_input",
            "view_mode": "tree,form",
            "domain": [("sale_order_id", "=", self.id)],
            "context": {"search_default_sale_order_id": self.id},
        }
