# -*- coding: utf-8 -*-
from odoo import models, fields, api
import base64


class AccountPayment(models.Model):
    _inherit = "account.payment"

    # survey_public_short_url = fields.Char(
    #     string="Survey Short URL",
    #     compute="_compute_survey_public_short_url",
    #     store=True,
    #     readonly=True,
    #     help="Taken from the related Sale Order(s) linked to invoices reconciled with this payment."
    # )
    #
    # @api.depends(
    #     "reconciled_invoice_ids",
    #     "reconciled_invoice_ids.invoice_line_ids",
    #     "reconciled_invoice_ids.invoice_line_ids.sale_line_ids",
    #     "reconciled_invoice_ids.invoice_line_ids.sale_line_ids.order_id",
    #     "reconciled_invoice_ids.invoice_line_ids.sale_line_ids.order_id.survey_public_short_url",
    # )
    # def _compute_survey_public_short_url(self):
    #     for pay in self:
    #         url = False
    #         # All SOs behind this payment's reconciled customer invoices (posted or not, paid or not)
    #         invs = pay.reconciled_invoice_ids.filtered(lambda m: m.move_type == "out_invoice")
    #         sos = invs.mapped("invoice_line_ids.sale_line_ids.order_id")
    #         if sos:
    #             # Prefer rental SO if it has a URL, else any SO with a URL
    #             rental_sos = sos.filtered(
    #                 lambda so: (getattr(so, "is_rental_order", False) or getattr(so, "is_rental_contract", False))
    #                            and so.survey_public_short_url
    #             )
    #             chosen = (rental_sos[:1] or sos.filtered(lambda s: s.survey_public_short_url)[:1])
    #             if chosen:
    #                 url = chosen.survey_public_short_url
    #         pay.survey_public_short_url = url

    def action_send_payment_whatsapp(self, template_name=None):
        WATemplate = self.env["whatsapp.template"].sudo()
        WAComposer = self.env["whatsapp.composer"].sudo()

        for pay in self:

            if not template_name:
                template_name = "payment_receipt"

            wa_template = WATemplate.search([
                ("model_id.model", "=", "account.payment"),
                ("template_name", "=", template_name),
            ], limit=1)
            if not wa_template or not wa_template.send_wp_message_on_confirm:
                continue

            attachment_id = False
            report_action = self.env.ref("account.action_report_payment_receipt", raise_if_not_found=False)
            if report_action:
                pdf_content, _ = report_action.sudo()._render_qweb_pdf(report_action.id, res_ids=[pay.id])
                attachment = self.env["ir.attachment"].sudo().create({
                    "name": f"{pay.name or 'Payment'}_Receipt.pdf",
                    "datas": base64.b64encode(pdf_content),
                    "mimetype": "application/pdf",
                    "res_model": "account.payment",
                    "res_id": pay.id,
                })
                attachment_id = attachment.id

            vals = {
                "res_model": "account.payment",
                "res_ids": pay.id,
                "wa_template_id": wa_template.id,
                **({"attachment_id": attachment_id} if attachment_id else {}),
            }
            WAComposer.with_context(active_id=pay.id, active_model="account.payment").sudo().create(
                vals).sudo().action_send_whatsapp_template()
