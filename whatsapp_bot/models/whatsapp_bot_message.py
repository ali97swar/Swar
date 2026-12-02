from odoo import models, fields

class WhatsAppBotMessage(models.Model):
    _name = "whatsapp.bot.message"
    _description = "WhatsApp Bot Message"

    name = fields.Char(required=True)
    reply_template_id = fields.Many2one('whatsapp.template', string="Reply Template", required=True)
    active = fields.Boolean(default=True)
