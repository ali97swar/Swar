from odoo import models
import base64

class AccountMove(models.Model):
    _inherit = 'account.move'

    def action_send_invoice_whatsapp(self):
        for invoice in self:
            if invoice.move_type != 'out_invoice' or invoice.state != 'posted':
                continue
            if not invoice.partner_id or not invoice.partner_id.mobile:
                continue

            wa_template = self.env['whatsapp.template'].sudo().search([
                ('model_id.model', '=', 'account.move'),
                ('template_name', '=', 'invoice'),
            ], limit=1)
            if not wa_template:
                continue

            report = self.env.ref('account.account_invoices')
            if not report:
                continue

            if wa_template.send_wp_message_on_confirm:
                pdf_content, _ = report.sudo()._render_qweb_pdf(report.id, res_ids=[invoice.id])
                attachment = self.env['ir.attachment'].sudo().create({
                    'name': f"{invoice.name}_Invoice.pdf",
                    'datas': base64.b64encode(pdf_content),
                    'mimetype': 'application/pdf',
                    'res_model': 'account.move',
                    'res_id': invoice.id,
                })

                self.env['whatsapp.composer'].with_context({'active_id': invoice.id, 'active_model': 'account.move'}).sudo().create({
                    'res_model': 'account.move',
                    'res_ids': invoice.id,
                    'wa_template_id': wa_template.id,
                    'attachment_id': attachment.id,
                }).sudo().action_send_whatsapp_template()

    def action_post(self):
        result = super().action_post()
        self.filtered(lambda inv: inv.move_type == 'out_invoice').action_send_invoice_whatsapp()
        return result

