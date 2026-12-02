from odoo import models, fields


class WhatsAppTemplate(models.Model):
    _inherit = 'whatsapp.template'

    send_wp_message_on_confirm = fields.Boolean(string="Auto Send Message on Confirm", default=True,
                                                help="This field is mainly used for custom templates that we customized to control."
                                                     " Sometimes we want to turn the function off to do some testing.")
