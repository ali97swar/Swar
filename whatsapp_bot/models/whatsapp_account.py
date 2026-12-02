from odoo import models

class WhatsAppAccount(models.Model):
    _inherit = 'whatsapp.account'

    def _process_messages(self, value):
        res = super()._process_messages(value)

        active_message = self.env['whatsapp.bot.message'].sudo().search([('active', '=', True)], limit=1)
        if not active_message or not active_message.reply_template_id:
            return res

        messages = value.get('messages', [])
        for msg in messages:
            phone = msg.get('from')
            if not phone:
                continue

            composer = self.env['whatsapp.composer'].sudo().create({
                'phone': phone,
                'wa_template_id': active_message.reply_template_id.id,
                'res_model': 'res.partner',
                'res_ids': [2]
            })
            composer.action_send_whatsapp_template()

        return res
