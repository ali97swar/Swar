# -*- coding: utf-8 -*-
from email.policy import default

from odoo import api, fields, models, _, Command
from datetime import date, datetime, timedelta, time
from dateutil.relativedelta import relativedelta
from odoo.tools import get_timedelta
import calendar
import pytz
import math
import json
from math import ceil
import datetime
from ast import literal_eval

from odoo.exceptions import ValidationError, UserError


class SaleRentalOrderCreateWizard(models.TransientModel):
    _inherit = 'sale.rental.order.create.wizard'

    employee_password = fields.Char(string='Password')

    advance_payment = fields.Float("Advance Payment", required=1, default=0)
    advance_payment_readonly = fields.Boolean(compute="_compute_advance_payment_readonly")

    driver_id = fields.Many2one('hr.employee', string="Driver", domain="[('job_id.is_driver','=',True)]")
    order_note = fields.Text(string="Note")

    journal_id = fields.Many2one(
        'account.journal',
        string='Advance Journal',
        domain="[('type','in',('bank','cash'))]"
    )

    tax_id = fields.Many2one(
        'account.tax',
        string="Tax",
        domain="[('type_tax_use', '=', 'sale')]",
        help="Select the VAT / Sales Tax to apply to all generated orders."
    )

    repeat_unit = fields.Selection(
        selection_add=[
            ('day_skip', 'Day skip'),
            ('week_skip', 'Week skip'),
            ('month_skip', 'Month skip'),
            ('year_skip', 'Year skip'),
        ]
    )

    # def _calculate_and_write_commission(self, orders, commission_per_day=2.0):
    #
    #     if not orders or not commission_per_day:
    #         return
    #
    #     # make sure we have a recordset
    #     orders = orders.sudo()
    #
    #     for order in orders:
    #         start_dt = order.rental_start_date
    #         end_dt = order.rental_return_date
    #
    #         # ensure datetimes
    #         if not start_dt or not end_dt:
    #             # skip if missing dates
    #             continue
    #
    #         # Convert string -> datetime if needed (usually Odoo gives real datetimes)
    #         if isinstance(start_dt, str):
    #             start_dt = fields.Datetime.from_string(start_dt)
    #         if isinstance(end_dt, str):
    #             end_dt = fields.Datetime.from_string(end_dt)
    #
    #         # compute full days (ceil total seconds / 86400)
    #         delta_seconds = (end_dt - start_dt).total_seconds()
    #         days = int(math.ceil(delta_seconds / 86400.0)) if delta_seconds > 0 else 1
    #         if days < 1:
    #             days = 1
    #
    #         commission_amount = float(days) * float(commission_per_day)
    #
    #         # find employee to attribute commission to
    #         commission_employee = order.rental_employee_id or order.create_uid.employee_id or self.env.user.employee_id
    #
    #         existing = float(order.commission_amount or 0.0)
    #         new_total = existing + commission_amount
    #
    #         order.write({
    #             'commission_amount': new_total,
    #             'commission_employee_id': commission_employee.id if commission_employee else False,
    #         })

    @api.depends('order_id')
    def _compute_advance_payment_readonly(self):
        for rec in self:
            rec.advance_payment_readonly = bool(rec.order_id and rec.order_id.advance_payment_id)

    @api.onchange('schedule')
    def _onchange_schedule_set_driver(self):
        """ Auto-assign driver based on selected schedule """
        if self.schedule:
            driver = self.env['hr.employee'].sudo().search([
                ('job_id.is_driver', '=', True),
                ('schedule', '=', self.schedule)
            ], limit=1)
            self.driver_id = driver

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        order_id = self._context.get('default_order_id')
        if order_id:
            order = self.env['sale.order'].browse(order_id)
            if order.advance_payment_id:
                res['advance_payment'] = order.advance_payment_id.amount
            if order.driver_id:
                res['driver_id'] = order.driver_id
            if order.order_note:
                res['order_note'] = order.order_note
            existing_tax = order.order_line.mapped('tax_id')[:1]
            if existing_tax:
                res['tax_id'] = existing_tax.id
        return res

    # @api.model
    # def default_get(self, fields_list):
    #     res = super().default_get(fields_list)
    #     ctx = self.env.context
    #
    #     order = False
    #
    #     order_id = ctx.get('default_order_id')
    #     if order_id:
    #         order = self.env['sale.order'].browse(order_id)
    #
    #     elif ctx.get('active_model') == 'sale.order':
    #         if ctx.get('active_id'):
    #             order = self.env['sale.order'].browse(ctx['active_id'])
    #         elif ctx.get('active_ids'):
    #             order = self.env['sale.order'].browse(ctx['active_ids'][0])
    #
    #     if order:
    #         if 'order_id' in fields_list:
    #             res.setdefault('order_id', order.id)
    #
    #         if 'advance_payment' in fields_list and order.advance_payment_id:
    #             res['advance_payment'] = order.advance_payment_id.amount
    #
    #         if 'driver_id' in fields_list and order.driver_id:
    #             res['driver_id'] = order.driver_id.id
    #
    #         if 'order_note' in fields_list and order.order_note:
    #             res['order_note'] = order.order_note
    #
    #     return res

    def action_confirm(self):
        is_update = False
        repeat_related_order_name = []
        old_order_ids = self.env['sale.order']
        repeat_flag = self._to_bool(self.repeat)

        if self.order_id and self.order_id.repeat_related_order_ids:
            is_update = True
            old_order_ids = self.order_id.repeat_related_order_ids
            repeat_related_order_ids = self.order_id.repeat_related_order_ids.filtered(
                lambda o: o.rental_start_date.astimezone(
                    pytz.timezone(self.env.user.tz)
                ).date() >= date.today()
                          and o.state in ['draft', 'sent']
            ).sorted('rental_start_date')
            repeat_related_order_name = repeat_related_order_ids.mapped('name')
            repeat_related_order_ids.unlink()

        if not self.repeat_interval_day_ids:
            repeat_interval_day_ids = []
        else:
            repeat_interval_day_ids = self.repeat_interval_day_ids.ids

        repet_setting = {
            # 'repeat': self.repeat,
            'repeat': repeat_flag,
            'repeat_interval': self.repeat_interval,
            'repeat_unit': self.repeat_unit,
            'repeat_type': self.repeat_type,
            'repeat_until': self.repeat_until,
            'repeat_number': self.repeat_number,
            'repeat_interval_day_ids': repeat_interval_day_ids,
        }

        # quantity = self.quantity
        ds = fields.Datetime.to_datetime(self.date_start)
        de = fields.Datetime.to_datetime(self.date_end)

        if not ds or not de:
            raise ValidationError("Start/End datetime must be set.")

        delta = de - ds
        if delta.total_seconds() <= 0:
            raise ValidationError("End time must be after start time.")

        days = delta.days
        if days >= 1:
            quantity = days + 1
        else:
            quantity = round(delta.total_seconds() / 3600.0, 2)

        self.quantity = quantity

        schedule = self.schedule
        contract_type = self.contract_type
        tax_id = self.tax_id
        order_lines = []

        employee_passwords = self.env.user.employee_login_ids.mapped("employee_password")
        if self.employee_password not in employee_passwords:
            raise ValidationError("Wrong Password")
        else:
            employee_id = self.env.user.employee_login_ids.search(
                [('employee_password', '=', self.employee_password)]
            ).mapped("employee_id")

            for product_id in self.product_ids:
                order_lines.append((0, 0, {
                    'name': product_id.name,
                    'product_id': product_id.id,
                    'product_uom_qty': quantity or 1,
                    'tax_id': tax_id,
                }))
            if self.is_delivery and self.delivery_product_id:
                order_lines.append((0, 0, {
                    'name': self.delivery_product_id.name,
                    'product_id': self.delivery_product_id.id,
                    'product_uom_qty': 1,
                    'tax_id': tax_id,
                }))
            if self.is_tool and self.tool_product_id:
                order_lines.append((0, 0, {
                    'name': self.tool_product_id.name,
                    'product_id': self.tool_product_id.id,
                    'product_uom_qty': quantity,
                    'tax_id': tax_id,
                }))

            if contract_type == 'free':
                for line in order_lines:
                    line[2]['price_unit'] = 0

            # if self.repeat:
            if repeat_flag:
                if self.repeat_unit != 'week_day' and self.repeat_interval < 1:
                    raise ValidationError('A repeat interval must be positive or more than zero!')

                partner_id = self.partner_id

                if self.repeat_type == 'until':
                    repeat_until_date = self.repeat_until
                else:
                    repeat_until_date = date.today() + relativedelta(years=2)

                start_date = self.date_start.astimezone(pytz.timezone(self.env.user.tz))
                end_date = self.date_end.astimezone(pytz.timezone(self.env.user.tz))

                date_start = self.date_start.astimezone(pytz.timezone(self.env.user.tz))
                date_end = self.date_end.astimezone(pytz.timezone(self.env.user.tz))

                repeat_unit = self.repeat_unit
                repeat_interval = 0
                rental_order_list = []

                week_day_list = ['monday', 'tuesday', 'wednesday', 'thursday',
                                 'friday', 'saturday', 'sunday']
                week_day_dict = {
                    'monday': 1, 'tuesday': 2, 'wednesday': 3, 'thursday': 4,
                    'friday': 5, 'saturday': 6, 'sunday': 7,
                }

                unit_map = {
                    'day_skip': 'day',
                    'week_skip': 'week',
                    'month_skip': 'month',
                    'year_skip': 'year',
                }

                # ---------- X TIMES ----------
                if self.repeat_type == 'x_times':
                    if repeat_unit == 'week_day':
                        day_list = sorted(
                            self.repeat_interval_day_ids.mapped('day_name'),
                            key=week_day_list.index
                        )
                        order_count = self.repeat_number
                        if len(day_list):
                            addrelativedelta = get_timedelta(1, 'day')
                            # Complete current week
                            while start_date.isoweekday() != 1:
                                if start_date.strftime('%A').lower() in day_list and order_count > 0:
                                    rental_order_list.append({
                                        'partner_id': partner_id.id if partner_id else False,
                                        'rental_start_date': start_date.astimezone(pytz.timezone('UTC')).replace(
                                            tzinfo=None),
                                        'rental_return_date': end_date.astimezone(pytz.timezone('UTC')).replace(
                                            tzinfo=None),
                                        'is_rental_contract': True,
                                        'contract_type': contract_type,
                                        'schedule': schedule,
                                        'order_line': order_lines,
                                        'driver_id': self.driver_id.id,
                                        'is_tool': self.is_tool,
                                    })
                                    order_count -= 1
                                start_date = start_date + addrelativedelta
                                end_date = end_date + addrelativedelta

                            while order_count > 0:
                                for day in day_list:
                                    if order_count > 0:
                                        start_day_of_order = start_date + get_timedelta(week_day_dict.get(day) - 1,
                                                                                        'day')
                                        end_day_of_order = end_date + get_timedelta(week_day_dict.get(day) - 1, 'day')
                                        rental_order_list.append({
                                            'partner_id': partner_id.id if partner_id else False,
                                            'rental_employee_id': employee_id.id if employee_id else False,
                                            'rental_start_date': start_day_of_order.astimezone(
                                                pytz.timezone('UTC')).replace(tzinfo=None),
                                            'rental_return_date': end_day_of_order.astimezone(
                                                pytz.timezone('UTC')).replace(tzinfo=None),
                                            'is_rental_contract': True,
                                            'contract_type': contract_type,
                                            'schedule': schedule,
                                            'order_line': order_lines,
                                            'driver_id': self.driver_id.id,
                                        })
                                        order_count -= 1
                                addrelativedelta = get_timedelta(1, 'week')
                                start_date = start_date + addrelativedelta
                                end_date = end_date + addrelativedelta

                    else:
                        if repeat_unit in unit_map:
                            step_unit = unit_map[repeat_unit]
                            base_interval = self.repeat_interval or 1
                            step_size = base_interval * 2

                            current_start = date_start
                            current_end = date_end

                            for _ in range(self.repeat_number):
                                rental_order_list.append({
                                    'partner_id': partner_id.id if partner_id else False,
                                    'rental_employee_id': employee_id.id if employee_id else False,
                                    'rental_start_date': current_start.astimezone(pytz.timezone('UTC')).replace(
                                        tzinfo=None),
                                    'rental_return_date': current_end.astimezone(pytz.timezone('UTC')).replace(
                                        tzinfo=None),
                                    'is_rental_contract': True,
                                    'contract_type': contract_type,
                                    'schedule': schedule,
                                    'order_line': order_lines,
                                    'driver_id': self.driver_id.id,
                                })
                                delta = get_timedelta(step_size, step_unit)
                                current_start = current_start + delta
                                current_end = current_end + delta

                        else:
                            for num in range(1, self.repeat_number + 1):
                                rental_order_list.append({
                                    'partner_id': partner_id.id if partner_id else False,
                                    'rental_employee_id': employee_id.id if employee_id else False,
                                    'rental_start_date': date_start.astimezone(pytz.timezone('UTC')).replace(
                                        tzinfo=None),
                                    'rental_return_date': date_end.astimezone(pytz.timezone('UTC')).replace(
                                        tzinfo=None),
                                    'is_rental_contract': True,
                                    'contract_type': contract_type,
                                    'schedule': schedule,
                                    'order_line': order_lines,
                                })

                                repeat_interval += self.repeat_interval
                                addrelativedelta = get_timedelta(repeat_interval, repeat_unit)
                                date_start = start_date + addrelativedelta
                                date_end = end_date + addrelativedelta

                elif self.repeat_type == 'until' or self.repeat_type == 'forever':
                    if repeat_unit == 'week_day':
                        day_list = sorted(
                            self.repeat_interval_day_ids.mapped('day_name'),
                            key=week_day_list.index
                        )
                        if len(day_list):
                            addrelativedelta = get_timedelta(1, 'day')
                            while start_date.isoweekday() != 1:
                                if (start_date.strftime('%A').lower() in day_list and
                                        end_date.date() <= repeat_until_date):
                                    rental_order_list.append({
                                        'partner_id': partner_id.id if partner_id else False,
                                        'rental_employee_id': employee_id.id if employee_id else False,
                                        'rental_start_date': start_date.astimezone(pytz.timezone('UTC')).replace(
                                            tzinfo=None),
                                        'rental_return_date': end_date.astimezone(pytz.timezone('UTC')).replace(
                                            tzinfo=None),
                                        'is_rental_contract': True,
                                        'contract_type': contract_type,
                                        'schedule': schedule,
                                        'order_line': order_lines,
                                        'driver_id': self.driver_id.id,
                                    })
                                start_date = start_date + addrelativedelta
                                end_date = end_date + addrelativedelta

                            while end_date.date() <= repeat_until_date:
                                for day in day_list:
                                    start_day_of_order = start_date + get_timedelta(
                                        week_day_dict.get(day) - 1, 'day'
                                    )
                                    end_day_of_order = end_date + get_timedelta(
                                        week_day_dict.get(day) - 1, 'day'
                                    )
                                    if end_day_of_order.date() <= repeat_until_date:
                                        rental_order_list.append({
                                            'partner_id': partner_id.id if partner_id else False,
                                            'rental_employee_id': employee_id.id if employee_id else False,
                                            'rental_start_date': start_day_of_order.astimezone(
                                                pytz.timezone('UTC')).replace(tzinfo=None),
                                            'rental_return_date': end_day_of_order.astimezone(
                                                pytz.timezone('UTC')).replace(tzinfo=None),
                                            'is_rental_contract': True,
                                            'contract_type': contract_type,
                                            'schedule': schedule,
                                            'order_line': order_lines,
                                            'driver_id': self.driver_id.id,
                                        })
                                addrelativedelta = get_timedelta(1, 'week')
                                start_date = start_date + addrelativedelta
                                end_date = end_date + addrelativedelta
                    else:
                        if repeat_unit in unit_map:
                            step_unit = unit_map[repeat_unit]
                            base_interval = self.repeat_interval or 1
                            step_size = base_interval * 2

                            current_start = date_start
                            current_end = date_end

                            while current_end.date() <= repeat_until_date:
                                rental_order_list.append({
                                    'partner_id': partner_id.id if partner_id else False,
                                    'rental_employee_id': employee_id.id if employee_id else False,
                                    'rental_start_date': current_start.astimezone(pytz.timezone('UTC')).replace(
                                        tzinfo=None),
                                    'rental_return_date': current_end.astimezone(pytz.timezone('UTC')).replace(
                                        tzinfo=None),
                                    'is_rental_contract': True,
                                    'contract_type': contract_type,
                                    'schedule': schedule,
                                    'order_line': order_lines,
                                    'driver_id': self.driver_id.id,
                                })
                                delta = get_timedelta(step_size, step_unit)
                                current_start = current_start + delta
                                current_end = current_end + delta

                        else:
                            while date_end.date() <= repeat_until_date:
                                rental_order_list.append({
                                    'partner_id': partner_id.id if partner_id else False,
                                    'rental_employee_id': employee_id.id if employee_id else False,
                                    'rental_start_date': date_start.astimezone(pytz.timezone('UTC')).replace(
                                        tzinfo=None),
                                    'rental_return_date': date_end.astimezone(pytz.timezone('UTC')).replace(
                                        tzinfo=None),
                                    'is_rental_contract': True,
                                    'contract_type': contract_type,
                                    'schedule': schedule,
                                    'order_line': order_lines,
                                    'driver_id': self.driver_id.id,
                                })

                                repeat_interval += self.repeat_interval
                                addrelativedelta = get_timedelta(repeat_interval, repeat_unit)
                                date_start = start_date + addrelativedelta
                                date_end = end_date + addrelativedelta

                if rental_order_list:
                    order_name_count = 0
                    rental_order_count = len(rental_order_list)
                    if len(repeat_related_order_name):
                        for rron in repeat_related_order_name:
                            if rental_order_count > order_name_count:
                                rental_order_list[order_name_count]['name'] = rron
                                order_name_count += 1
                    if is_update:
                        new_rental_order_list = []
                        for rental_order in rental_order_list:
                            if (rental_order.get('rental_start_date') and
                                    rental_order.get('rental_start_date').date() > date.today()):
                                new_rental_order_list.append(rental_order)
                        rental_order_list = new_rental_order_list
                    rental_order = self.env['sale.order'].with_context(in_rental_app=True).create(rental_order_list)

                    # --- Calculate commission for repeat-created orders ---
                    # try:
                    #     self._calculate_and_write_commission(rental_order, commission_per_day=2.0)
                    # except Exception:
                    #     # ignore calculation errors but continue
                    #     pass

            else:
                if is_update and self.date_start.date() < date.today():
                    raise ValidationError(_('You can not update previous date order'))

                rental_order_data = {
                    'partner_id': self.partner_id.id if self.partner_id else False,
                    'rental_employee_id': employee_id.id if employee_id else False,
                    'rental_start_date': self.date_start,
                    'rental_return_date': self.date_end,
                    'is_rental_contract': False,
                    'contract_type': contract_type,
                    'schedule': schedule,
                    'order_line': order_lines,
                    'driver_id': self.driver_id.id,
                    'order_note': self.order_note,
                    'is_tool': self.is_tool,
                }
                if len(repeat_related_order_name):
                    rental_order_data['name'] = repeat_related_order_name[0]

                employees = []
                for product in self.product_ids:
                    employees.append(product.employee_id.id)

                on_leave = self.env['hr.leave'].search_count([
                    ('employee_id', 'in', employees),
                    ('state', '=', 'validate'),
                    ('date_from', '<=', self.date_end),
                    ('date_to', '>=', self.date_start),
                ])
                if on_leave:
                    raise ValidationError("This employee is on leave.")

                existing_orders = self.env['sale.order'].search([
                    ('rental_start_date', '<=', self.date_end),
                    ('rental_return_date', '>=', self.date_start),
                    ('order_line.product_id', 'in', self.product_ids.ids),
                ])
                date_start_tz = self.date_start.astimezone(pytz.timezone(self.env.user.tz))
                hour = date_start_tz.hour
                if 21 <= hour or hour < 6:
                    raise ValidationError("You cannot select a time between 9 PM and 6 AM.")

                if existing_orders:
                    raise UserError('Already booked !')

                rental_order = self.env['sale.order'].with_context(in_rental_app=True).create(rental_order_data)

                # --- Calculate commission for the single-created order ---
                # try:
                #     self._calculate_and_write_commission(rental_order, commission_per_day=2.0)
                # except Exception:
                #     pass

            # Link repeat settings
            rental_order.write({
                "repeat_related_order_ids": [(6, 0, rental_order.ids)],
                'repeat_setting_config': repet_setting,
                "is_rental_contract": repeat_flag,
            })

            # Advance payment logic
            if self.advance_payment > 0:
                # choose target orders based on repeat_related_order_name if provided
                # if self.repeat:
                if repeat_flag:
                    if repeat_related_order_name:
                        orders_to_pay = self.env['sale.order']
                        for nm in repeat_related_order_name:
                            found = rental_order.filtered(lambda o, name=nm: o.name == name)
                            if found:
                                orders_to_pay |= found[:1]
                    else:
                        orders_to_pay = rental_order
                else:
                    orders_to_pay = rental_order[:1]

                if not orders_to_pay or not orders_to_pay.exists():
                    orders_to_pay = rental_order[:1]

                num_visits = len(orders_to_pay) if len(orders_to_pay) > 0 else 1
                per_visit = float(round(self.advance_payment / num_visits, 2))
                last_amount = float(round(self.advance_payment - per_visit * (num_visits - 1), 2))

                selected_journal = self.journal_id or self.env['account.journal'].search(
                    [('type', 'in', ('bank', 'cash'))], limit=1)
                if not selected_journal:
                    raise ValidationError(
                        _("Please configure at least one Bank or Cash journal for advance payments or choose a journal."))

                payment_method = self.env.ref('account.account_payment_method_manual_in')

                for idx, order in enumerate(orders_to_pay):
                    amount = per_visit if idx < (num_visits - 1) else last_amount
                    if amount <= 0:
                        continue
                    payment_vals = {
                        'payment_type': 'inbound',
                        'partner_type': 'customer',
                        'partner_id': order.partner_id.id,
                        'amount': amount,
                        'is_advance_payment': True,
                        'payment_method_id': payment_method.id,
                        'journal_id': selected_journal.id,
                        'date': fields.Date.context_today(self),
                        'ref': f"Advance Payment for Rental Order {order.name}",
                    }
                    payment = self.env['account.payment'].create(payment_vals)
                    payment.action_post()
                    order.advance_payment_id = payment.id

            if is_update:
                all_rental_order = (old_order_ids + rental_order).exists()
                all_rental_order.write({
                    "repeat_related_order_ids": [(6, 0, all_rental_order.ids)],
                    "repeat_setting_config": repet_setting,
                })
        return True


    @api.onchange('from_hour_12', 'from_minute', 'from_ampm')
    def _onchange_from_time_12(self):
        super()._onchange_from_time_12()
        self.update_quantity()

    @api.onchange('to_hour_12', 'to_minute', 'to_ampm')
    def _onchange_to_time_12(self):
        super()._onchange_to_time_12()
        self.update_quantity()
