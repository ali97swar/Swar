# -*- coding: utf-8 -*-
from odoo import fields, models, _
from odoo.exceptions import UserError
from odoo.tools import html_escape


class SaleOrderCancellationDetails(models.TransientModel):
    _name = 'sale.order.cancellation.details'
    _description = "Sale Order Cancellation Details"

    CANCEL_BY_SELECTION = [
        ('company', 'Company'),
        ('customer', 'Customer'),
    ]

    cancel_by = fields.Selection(
        selection=CANCEL_BY_SELECTION,
        string="Cancel Responsible",
        required=True,
        default='customer',
    )

    cancel_reason = fields.Text(
        string="Cancellation Reason",
        required=True,
    )

    order_id = fields.Many2one(
        'sale.order',
        string="Sale Order",
        required=True,
        ondelete='cascade',
    )

    cancellation_requested = fields.Boolean(
        string="Cancellation Requested",
        default=False,
    )

    decision = fields.Selection([
        ('approve', 'Approve'),
        ('reject', 'Reject')
    ], string="Decision",)

    def _get_order_backend_link(self, order):
        """Return absolute backend URL to open the sale order form view."""
        base_url = (
            self.env['ir.config_parameter'].sudo()
            .get_param('web.base.url') or ''
        )
        base_url = base_url.rstrip('/')  # avoid double slashes
        return f"{base_url}/web#id={order.id}&model=sale.order&view_type=form"

    def _get_manager_users_for_order(self, order):
        """Return a recordset of manager users to notify (team user + sales managers group + fallback admin)."""
        env = self.env
        manager_users = env['res.users'].browse()

        if order.team_id and order.team_id.user_id:
            manager_users |= order.team_id.user_id

        group_manager = env.ref('sales_team.group_sale_manager', raise_if_not_found=False)
        if group_manager:
            manager_users |= group_manager.users

        # fallback to admin if nothing found
        if not manager_users:
            admin = env.ref('base.user_admin', raise_if_not_found=False)
            if admin:
                manager_users |= admin

        # Ensure uniqueness and active users only
        manager_users = manager_users.sorted().filtered(lambda u: u.active)

        return manager_users

    def action_confirm_cancel(self):
        self.ensure_one()
        order = self.order_id.sudo()

        if not (self.cancel_by and self.cancel_reason):
            raise UserError(_("Cancel By and Reason for Cancellation must be provided."))

        # Update order fields
        order.write({
            'cancel_by': self.cancel_by,
            'cancel_reason': self.cancel_reason,
            'cancellation_requested': True,
        })

        # Prepare plain-text activity note (no HTML, safe for activities)
        backend_link = self._get_order_backend_link(order)
        requested_by = self.env.user.name
        responsible = dict(self.CANCEL_BY_SELECTION).get(self.cancel_by, '')
        reason_text = self.cancel_reason.strip()

        activity_note = (
            f"Cancellation requested for: {order.name} (id={order.id})\n\n"
            f"Requested by: {requested_by}\n"
            f"Responsible: {responsible}\n\n"
            f"Reason:\n{reason_text}\n\n"
            f"Open in backend: {backend_link}"
        )

        # Get managers
        manager_users = self._get_manager_users_for_order(order)
        if not manager_users:
            raise UserError(_("No manager users found to assign activities to."))

        # Determine activity type: prefer custom, fallback to default 'To Do' activity
        activity_type = self.env.ref('wt_scheduled_rental_order.mail_activity_data_cancel_approval', raise_if_not_found=False)
        if not activity_type:
            activity_type = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)

        # Get res_model_id safely
        res_model = 'sale.order'
        res_model_id = self.env['ir.model'].sudo()._get(res_model).id

        # Create one activity per manager (sudo for permission safety)
        Activity = self.env['mail.activity'].sudo()
        for mgr in manager_users:
            Activity.create({
                'res_model_id': res_model_id,
                'res_id': order.id,
                'activity_type_id': activity_type.id if activity_type else False,
                'summary': _('Approve or Refuse cancellation: %s') % order.name,
                'note': activity_note,
                'user_id': mgr.id,
                'date_deadline': fields.Date.context_today(self),
            })

        # Close the wizard (no chatter/email/notification)
        return {'type': 'ir.actions.act_window_close'}