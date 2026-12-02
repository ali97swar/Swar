# -*- coding: utf-8 -*-
from odoo import http
from odoo.http import request


class SaleSurveyShortController(http.Controller):
    @http.route(['/s/<string:st>'], type='http', auth='public', website=True, csrf=False)
    def survey_short(self, st, **kw):
        Link = request.env["sale.order.survey.link"].sudo()
        UserInput = request.env["survey.user_input"].sudo()

        link = Link.search([("short_token", "=", st)], limit=1)
        if not link or not link.sale_order_id or not link.survey_id:
            return request.redirect("/")

        user_inout = link.user_input_id
        if not user_inout:
            user_inout = UserInput.search([
                ("survey_id", "=", link.survey_id.id),
                ("sale_order_id", "=", link.sale_order_id.id),
            ], order="id desc", limit=1)

        if not user_inout:
            user_inout = UserInput.create({
                "survey_id": link.survey_id.id,
                "partner_id": link.sale_order_id.partner_id.id,
                "email": link.sale_order_id.partner_id.email or False,
                "sale_order_id": link.sale_order_id.id,
                "state": "new",
            })

        if link.user_input_id.id != user_inout.id:
            link.user_input_id = user_inout.id

        # return request.redirect(f"/survey/{user_inout.survey_id.access_token}/{user_inout.access_token}")

        return request.redirect(f"/survey/start/{user_inout.survey_id.access_token}?answer_token={user_inout.access_token}")

