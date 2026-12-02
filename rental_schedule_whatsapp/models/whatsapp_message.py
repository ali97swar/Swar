import re
import logging

from odoo import models, fields, api, _, Command

_logger = logging.getLogger(__name__)

class WhatsAppMessage(models.Model):
    _inherit = 'whatsapp.message'

    def _send_cron(self):
        """Send all outgoing messages EXCEPT driver schedule messages, with consolidated logging."""
        drivers_template = self.env['whatsapp.template'].sudo()._find_default_for_model('sale.rental.schedule')

        domain = [('state', '=', 'outgoing'), ('wa_template_id', '!=', False)]
        bypassed = False

        if drivers_template:
            domain.append(('wa_template_id', '!=', drivers_template.id))
            bypassed = True

        records = self.search(domain, order='wa_template_id', limit=500)

        records._send_message(with_commit=True)

        if bypassed:
            self.env['ir.logging'].sudo().create({
                'name': 'WhatsApp Cron Bypass',
                'type': 'server',
                'dbname': self._cr.dbname,
                'level': 'INFO',
                'message': (
                    f"===== WhatsApp Cron Execution =====\n"
                    f"Operation        : Send Messages via Cron\n"
                    f"Driver Template  : {drivers_template.name if drivers_template else 'Not Found'}\n"
                    f"Driver Bypass    : {'YES' if bypassed else 'NO'}\n"
                    f"Total Messages Sent: {len(records)}\n"
                    f"Bypassed Template ID: {drivers_template.id if drivers_template else 'N/A'}\n"
                    f"=================================="
                ),
                'path': __name__,
                'func': '_send_cron',
                'line': '0',
            })

        if len(records) == 500:
            self.env.ref('whatsapp.ir_cron_send_whatsapp_queue')._trigger()

