from odoo import models, fields, api
import json


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_confirm(self):
        result = super().action_confirm()
        self.filtered(lambda o: not o.is_rental_contract).action_send_booking_whatsapp()
        return result

    def action_send_booking_whatsapp(self):
        for order in self:
            if not order.partner_id or not order.partner_id.mobile:
                continue

            wa_template = self.env['whatsapp.template'].sudo().search([
                ('model_id.model', '=', 'sale.order'),
                ('template_name', '=', 'booking_order_details'),
            ], limit=1)

            if not wa_template:
                continue

            if wa_template.send_wp_message_on_confirm:
                self.env['whatsapp.composer'].with_context({'active_id': order.id, 'active_model': 'sale.order'}).sudo().create({
                    'res_model': 'sale.order',
                    'res_ids': order.id,
                    'wa_template_id': wa_template.id,
                }).action_send_whatsapp_template()
