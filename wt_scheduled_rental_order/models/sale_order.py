# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError

schedule_options = [
    ('dumistan', 'Dumistan'),
    ('qalali', 'Qalali'),
    ('jidali', 'Jid Ali'),
    ('karbabad', 'Karbabad'),

]

contract_options = [
    ('verbal', 'Verbal'),
    ('free', 'Free')
]


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    is_rental_contract = fields.Boolean(string="Is Contract")
    rental_amount_residual = fields.Float(compute="_compute_rental_amount_residual")
    schedule = fields.Selection(selection=schedule_options, string="Schedule")
    # is_verbal_contract = fields.Boolean(string="Verbal Contract")
    # is_free_contract = fields.Boolean(string="Free Contract")
    contract_type = fields.Selection(selection=contract_options, string="Contract Type")
    repeat_related_order_ids = fields.Many2many(comodel_name='sale.order', relation='repeat_related_rental_order_rel',
                                                column1='rental_order_id', column2='rental_related_order_id')
   

    cancel_by = fields.Selection(
        selection=[
            ('company', 'Company'),
            ('customer', 'Customer')
        ],
        string="Cancel Responsible",
    )
    cancel_reason = fields.Text(string="Cancellation Reason")

    cancellation_requested = fields.Boolean(string="Cancellation Requested", default=False, copy=False)

    repeat_setting_config = fields.Char()

    rental_day_part = fields.Selection([('am', 'AM'), ('pm', 'PM')], string="Day Part", store=True, index=True,
                                       compute="_compute_rental_day_part")

    @api.depends('rental_start_date')
    def _compute_rental_day_part(self):
        for order in self:
            if order.rental_start_date:
                dt_local = fields.Datetime.context_timestamp(order, order.rental_start_date)
                order.rental_day_part = 'am' if dt_local.hour < 12 else 'pm'
            else:
                order.rental_day_part = False

    @api.depends('invoice_ids')
    def _compute_rental_amount_residual(self):
        for rec in self:
            rec.rental_amount_residual = rec.amount_total - (
                        sum(rec.invoice_ids.mapped('amount_total')) - sum(rec.invoice_ids.mapped('amount_residual')))

    def write(self, vals):
        res = super(SaleOrder, self).write(vals)
        if vals.get('rental_start_date') or vals.get('rental_return_date'):
            quantity = self.duration_days
            if not quantity:
                quantity = self.remaining_hours
            self.order_line.filtered(lambda l: l.is_rental).update({'product_uom_qty': quantity})
        return res

    def action_cancel(self):
        if any(order.locked for order in self):
            raise UserError(_("You cannot cancel a locked order. Please unlock it first."))
        cancel_warning = self._show_cancel_wizard()
        if cancel_warning:
            self.ensure_one()
            template_id = self.env['ir.model.data']._xmlid_to_res_id(
                'sale.mail_template_sale_cancellation', raise_if_not_found=False
            )
            lang = self.env.context.get('lang')
            template = self.env['mail.template'].browse(template_id)
            if template.lang:
                lang = template._render_lang(self.ids)[self.id]
            ctx = {
                'default_template_id': template_id,
                'default_order_id': self.id,
                'mark_so_as_canceled': True,
                'default_email_layout_xmlid': "mail.mail_notification_layout_with_responsible_signature",
                'model_description': self.with_context(lang=lang).type_name,
            }
            return {
                'name': _('Cancel %s', self.type_name),
                'view_mode': 'form',
                'res_model': 'sale.order.cancel',
                'view_id': self.env.ref('sale.sale_order_cancel_view_form').id,
                'type': 'ir.actions.act_window',
                'context': ctx,
                'target': 'new'
            }
        else:
            return {
                'type': 'ir.actions.act_window',
                'name': 'Cancellation Details',
                'res_model': 'sale.order.cancellation.details',
                'view_mode': 'form',
                'view_id': self.env.ref('wt_scheduled_rental_order.view_sale_order_cancellation_details_form').id,
                'target': 'new',
                'context': {'default_order_id': self.id}
            }

    def action_manager_approve_cancel(self):
        for order in self:
            order._action_cancel()
            activity_type_id = self.env.ref('mail.mail_activity_data_todo').id
            order.activity_ids.filtered(lambda a: a.activity_type_id.id == activity_type_id).action_done()
            order.write({'cancellation_requested': False})
            order.message_post(body=_("Cancellation Request Approved by Manager."))

    def action_manager_refuse_cancel(self):
        self.ensure_one()
        if not self.env.user.has_group('sales_team.group_sale_manager'):
            raise UserError(_("You are not authorized to refuse this cancellation."))

        activity_type_id = self.env.ref('mail.mail_activity_data_todo').id
        self.activity_ids.filtered(lambda a: a.activity_type_id.id == activity_type_id and a.summary.startswith(
            'Approval Request:')).action_feedback(
            feedback=_("Cancellation Refused.")
        )
        self.write({
            'cancellation_requested': False,
        })
        self.message_post(body=_("Cancellation Request Refused by Manager. The order remains active."))
        return True
