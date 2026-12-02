from odoo import models, fields, api
from odoo.exceptions import UserError
from datetime import datetime


class SwarRentalContractDeletionWizard(models.TransientModel):
    _name = 'swar.rental.contract.deletion.wizard'
    _description = "Swar Rental Contract Deletion Wizard"

    sale_order_id = fields.Many2one(
        'sale.order',
        string="Rental Sale Order",
        domain="[('state', 'in', ('draft', 'cancel')), ('is_rental_order', '=', True)]",
        required=True,
    )

    repeat_related_order_ids = fields.Many2many(
        comodel_name='sale.order',
        relation='rental_contract_deletion_rel',
        column1='wizard_id',
        column2='related_order_id',
        string="Related Rental Sale Orders",
        readonly=True,
        compute='_compute_repeat_related_order_ids',
    )

    delete_main_order = fields.Boolean(
        string="Also delete main rental order",
        help="If enabled, the selected main rental sale order will also be cancelled and deleted.",
        default=False,
    )

    @api.depends('sale_order_id')
    def _compute_repeat_related_order_ids(self):
        for record in self:
            if record.sale_order_id:
                main = record.sale_order_id
                related = main.repeat_related_order_ids.filtered(
                    lambda r: r.state in ('draft', 'cancel')
                    and r.is_rental_order
                    and r.id != main.id
                )
                record.repeat_related_order_ids = related
            else:
                record.repeat_related_order_ids = False

    def action_cancel_delete_orders(self):
        self.ensure_one()

        if not self.env.user.has_group('swar_rental_contract_deletion.group_rental_contract_deletion_user'):
            raise UserError("You are not authorized to perform this action.")

        main_order = self.sale_order_id

        related_orders = main_order.repeat_related_order_ids.filtered(
            lambda r: r.state in ('draft', 'cancel')
            and r.is_rental_order
            and r.id != main_order.id
        )

        affected_orders = related_orders.mapped('name')
        user = self.env.user
        now = datetime.now()

        to_cancel_related = related_orders.filtered(lambda r: r.state != 'cancel')
        if to_cancel_related:
            to_cancel_related.sudo()._action_cancel()
            for order in to_cancel_related:
                print("Related order cancelled:", order.name)

        if related_orders:
            related_orders.sudo().unlink()

        main_deleted = False
        if self.delete_main_order and main_order:
            if main_order.state != 'cancel':
                main_order.sudo()._action_cancel()
                # print("Main order cancelled:", main_order.name)
            main_order_name = main_order.name
            main_order.sudo().unlink()
            main_deleted = True
            # main_order_id = main_order.id
            # print("Main order deleted:", main_order_name, main_order_id)
        else:
            main_order_name = main_order.name if main_order else False

        msg = (
            f"User {user.name} (ID: {user.id}) deleted related rental orders "
            f"{affected_orders} from rental order {main_order_name} at {now}"
        )
        if main_deleted:
            msg += " (main order also deleted)."

        log_vals = {
            'name': 'Rental Contract Deletion Wizard',
            'type': 'server',
            'dbname': self.env.cr.dbname,
            'level': 'INFO',
            'message': msg,
            'path': 'swar.rental_contract_deletion.wizard',
            'func': 'action_cancel_delete_orders',
            'create_uid': user.id,
            'line': 0,
        }
        self.env['ir.logging'].sudo().create(log_vals)

        return {'type': 'ir.actions.act_window_close', 'tag': 'reload'}
