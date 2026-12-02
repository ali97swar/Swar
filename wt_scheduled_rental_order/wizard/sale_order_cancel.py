# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrderCancel(models.TransientModel):
    _inherit = 'sale.order.cancel'


    def action_cancel(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Cancellation Details',
            'res_model': 'sale.order.cancellation.details',
            'view_mode': 'form',
            'view_id': self.env.ref('wt_scheduled_rental_order.view_sale_order_cancellation_details_form').id,
            'target': 'new',
            'context': {'default_order_id': self.order_id.id}
        }
class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_approve(self):
        for order in self:
            order.message_post(body="Sale Order Approved")
            # mark all related activities done
            activities = self.env['mail.activity'].search([('res_id','=',order.id),('res_model','=','sale.order')])
            activities.action_done()
        return True

    def action_reject(self):
        for order in self:
            order.message_post(body="Sale Order Rejected")
            activities = self.env['mail.activity'].search([('res_id','=',order.id),('res_model','=','sale.order')])
            activities.action_done()
        return True

class MailActivity(models.Model):
    _inherit = 'mail.activity'

    def action_approve_so(self):
        """ Method called by the 'Approve' button in the activity """
        for activity in self:
            if activity.res_model == 'sale.order':
                order = self.env['sale.order'].browse(activity.res_id)
                # Logic to approve the sale order (e.g., custom state or confirming)
                order.action_confirm()
                activity.action_feedback(feedback=_("Approved and Order Confirmed."))
        return True

    def action_reject_so(self):
        """ Method called by the 'Reject' button in the activity """
        for activity in self:
            if activity.res_model == 'sale.order':
                order = self.env['sale.order'].browse(activity.res_id)
                # Logic to reject/cancel the sale order
                order.action_cancel()
                activity.action_feedback(feedback=_("Rejected and Order Cancelled."))
        return True