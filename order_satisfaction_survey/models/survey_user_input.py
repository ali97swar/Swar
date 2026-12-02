from odoo import fields, models


class SurveyUserInput(models.Model):
    _inherit = "survey.user_input"

    sale_order_id = fields.Many2one("sale.order", string="Sale Order", index=True)

    def write(self, vals):
        res = super().write(vals)
        if 'state' in vals and vals['state'] == 'done':
            Link = self.env['sale.order.survey.link'].sudo()
            for ui in self:
                if ui.sale_order_id:
                    continue
                dom = [('survey_id', '=', ui.survey_id.id)]
                if ui.partner_id:
                    dom += [('partner_id', '=', ui.partner_id.id)]
                links = Link.search(dom, limit=2)
                if len(links) == 1:
                    ui.sale_order_id = links.sale_order_id.id
                    if not links.user_input_id or links.user_input_id.id != ui.id:
                        links.user_input_id = ui.id
        return res
