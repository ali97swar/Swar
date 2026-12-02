# -*- coding: utf-8 -*-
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
from odoo.addons.wt_scheduled_rental_order.models.sale_order import schedule_options, contract_options


class SaleRentalOrderCreateWizard(models.TransientModel):
    _name = 'sale.rental.order.create.wizard'

    nationality_ids = fields.Many2many('res.country', compute='get_all_nationalities')
    nationality_id = fields.Many2one('res.country', domain="[('id', 'in', nationality_ids)]")
    product_nationality_ids = fields.Many2many('res.country', domain="[('id', 'in', nationality_ids)]")
    partner_id = fields.Many2one('res.partner', string="Customer", required=1)

    schedule = fields.Selection(selection=schedule_options, string="Schedule")

    product_ids = fields.Many2many(
        'product.product', 'rental_order_wizard_product_rel',
        column1='rental_order_id', column2='product_id',
        domain="[('rent_ok', '=', True), '&',"
               "('nationality_id', 'in', product_nationality_ids), "
               "('employee_id.schedule', '=', schedule)]",
        required=1,
    )

    quantity = fields.Float("Quantity", required=1)
    date_start = fields.Datetime("Date Start", required=1)
    date_end = fields.Datetime("Date End", required=1)

    @api.constrains('quantity')
    def _check_positive_qty(self):
        if self.quantity <= 0:
            raise ValidationError("The total hours (quantity) must be greater than zero!")

    from_hour = fields.Float()
    to_hour = fields.Float()

    from_hour_12 = fields.Selection(
        [(str(i), str(i)) for i in range(1, 13)],
        string="From Hour",
        default='8',
        required=True
    )
    from_minute = fields.Selection(
        [('0', '00'), ('15', '15'), ('30', '30'), ('45', '45')],
        string="Min",
        default='0',
        required=True
    )
    from_ampm = fields.Selection(
        [('am', 'AM'), ('pm', 'PM')],
        string="AM/PM",
        default='am',
        required=True
    )

    to_hour_12 = fields.Selection(
        [(str(i), str(i)) for i in range(1, 13)],
        string="To Hour",
        default='10',
        required=True
    )
    to_minute = fields.Selection(
        [('0', '00'), ('15', '15'), ('30', '30'), ('45', '45')],
        string="Min",
        default='0',
        required=True
    )
    to_ampm = fields.Selection(
        [('am', 'AM'), ('pm', 'PM')],
        string="AM/PM",
        default='am',
        required=True
    )

    repeat = fields.Boolean("Repeat")
    repeat_interval = fields.Integer("Repeat every", default=1)
    repeat_interval_day_ids = fields.Many2many(
        'week.days', 'rental_order_wizard_week_days_rel',
        column1='rental_order_id', column2='week_day_id',
        string="Repeat every days"
    )
    repeat_unit = fields.Selection([
        ('day', 'Days'),
        ('week', 'Weeks'),
        ('week_day', 'Week Days'),
        ('month', 'Months'),
        ('year', 'Years'),
    ], default='week')
    repeat_type = fields.Selection(
        [('forever', 'Forever'), ('until', 'Until'), ('x_times', 'Number of Occurrences')],
        string='Repeat Type',
        default='forever'
    )
    repeat_until = fields.Date(
        "Repeat Until",
        default=lambda self: date.today() + relativedelta(weeks=+1),
        readonly=False
    )
    repeat_number = fields.Integer("Repetitions", default=1)
    is_delivery = fields.Boolean('Delivery', default=True)
    delivery_product_id = fields.Many2one(
        'product.product',
        string="Delivery Product",
        domain="[('type', '=', 'service')]"
    )
    contract_type = fields.Selection(selection=contract_options, string="Contract Type")
    order_id = fields.Many2one('sale.order')
    repeat_related_order_ids = fields.Many2many(
        'sale.order',
        relation='repeat_related_rental_order_wizard_rel',
        column1='rental_wizard_order_id', column2='rental_related_order_id'
    )

    is_tool = fields.Boolean('Tools', default=False)
    tool_product_id = fields.Many2one(
        'product.product',
        string="Tool Product",
        domain="[('type', '=', 'service')]"
    )

    def _convert_12_to_24(self, hour_12, minute, ampm):
        """hour_12, minute are strings from selection; return float hour 0–23.xxx"""
        if not hour_12:
            return None
        h = int(hour_12) % 12
        if ampm == 'pm':
            h += 12
        m = int(minute or '0')
        return h + (m / 60.0)

    def _to_bool(self, v):
        """Normalize any value into a real boolean (handles 'False'/'0' strings coming from context)."""
        if isinstance(v, bool):
            return v
        if v is None:
            return False
        if isinstance(v, (int, float)):
            return bool(v)
        if isinstance(v, str):
            return v.strip().lower() in ('1', 'true', 't', 'yes', 'y', 'on')
        return False

    def _init_12h_from_datetime(self):
        """
        When wizard opens with date_start/date_end already set,
        initialize the 12h fields from those datetimes (user timezone).
        """
        for rec in self:
            if rec.date_start:
                dt_local = fields.Datetime.context_timestamp(rec, rec.date_start)
                h24 = dt_local.hour
                m = dt_local.minute
                ampm = 'am'
                if h24 == 0:
                    h12 = 12
                elif h24 == 12:
                    h12 = 12
                    ampm = 'pm'
                elif h24 > 12:
                    h12 = h24 - 12
                    ampm = 'pm'
                else:
                    h12 = h24
                m_rounded = int(round(m / 15.0) * 15) % 60
                rec.from_hour_12 = str(h12)
                rec.from_minute = str(m_rounded)
                rec.from_ampm = ampm
                rec.from_hour = h24 + m / 60.0

            if rec.date_end:
                dt_local = fields.Datetime.context_timestamp(rec, rec.date_end)
                h24 = dt_local.hour
                m = dt_local.minute
                ampm = 'am'
                if h24 == 0:
                    h12 = 12
                elif h24 == 12:
                    h12 = 12
                    ampm = 'pm'
                elif h24 > 12:
                    h12 = h24 - 12
                    ampm = 'pm'
                else:
                    h12 = h24
                m_rounded = int(round(m / 15.0) * 15) % 60
                rec.to_hour_12 = str(h12)
                rec.to_minute = str(m_rounded)
                rec.to_ampm = ampm
                rec.to_hour = h24 + m / 60.0

    @api.onchange('from_hour_12', 'from_minute', 'from_ampm')
    def _onchange_from_time_12(self):
        for rec in self:
            h_float = rec._convert_12_to_24(rec.from_hour_12, rec.from_minute, rec.from_ampm)
            if h_float is not None:
                rec.from_hour = h_float
                rec.update_date_start()

    @api.onchange('to_hour_12', 'to_minute', 'to_ampm')
    def _onchange_to_time_12(self):
        for rec in self:
            h_float = rec._convert_12_to_24(rec.to_hour_12, rec.to_minute, rec.to_ampm)
            if h_float is not None:
                rec.to_hour = h_float
                rec.update_date_end()

    @api.onchange('product_nationality_ids')
    def update_products_ids(self):
        if self.product_nationality_ids:
            self.write({'product_ids': [(5, 0, 0)]})

    @api.depends('nationality_id')
    def get_all_nationalities(self):
        self.nationality_ids = self.env['hr.employee'].search(
            [('country_id', '!=', False)]
        ).mapped('country_id').ids

    @api.onchange('from_hour')
    def update_date_start(self):
        for record in self:
            if record.date_start and record.from_hour is not None:
                local_date_start = fields.Datetime.context_timestamp(record, record.date_start)
                hour = int(record.from_hour)
                minute = int((record.from_hour % 1) * 60)
                updated_date_start = local_date_start.replace(hour=hour, minute=minute, second=0, microsecond=0)
                utc_date_start = updated_date_start.astimezone(pytz.utc)
                record.date_start = fields.Datetime.to_string(utc_date_start)

    @api.onchange('to_hour')
    def update_date_end(self):
        for record in self:
            if record.date_end and record.to_hour is not None:
                local_date_end = fields.Datetime.context_timestamp(record, record.date_end)
                hour = int(record.to_hour)
                minute = int((record.to_hour % 1) * 60)
                updated_date_end = local_date_end.replace(hour=hour, minute=minute, second=0, microsecond=0)
                utc_date_end = updated_date_end.astimezone(pytz.utc)
                record.date_end = fields.Datetime.to_string(utc_date_end)

    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)

        if defaults.get('date_end') and defaults.get('date_start'):
            delta = defaults.get('date_end') - defaults.get('date_start')
            days = delta.days
            if days >= 1:
                quantity = days + 1
            else:
                hours = delta.total_seconds() / 3600.0
                quantity = round(hours, 2)
            defaults['quantity'] = quantity

        params = self.env['ir.config_parameter'].sudo()
        tool_product_id = literal_eval(
            params.get_param('wt_scheduled_rental_order.rental_tool_default_product_id', 'False')
        )
        delivery_product_id = literal_eval(
            params.get_param('wt_scheduled_rental_order.rental_delivery_default_product_id', 'False')
        )
        if delivery_product_id:
            defaults['delivery_product_id'] = int(delivery_product_id)
        if tool_product_id:
            defaults['tool_product_id'] = int(tool_product_id)

        # -------- copy data from order_id (original logic) --------
        if defaults.get('order_id'):
            order_id = self.env['sale.order'].browse(defaults.get('order_id'))
            repet_config = eval(order_id.repeat_setting_config or '{}')
            repeat_interval_day_ids = self.env['week.days'].search(
                [('id', 'in', repet_config.get('repeat_interval_day_ids', []))]
            )

            if order_id:
                quantity = (order_id.rental_return_date - order_id.rental_start_date).days + 1
                if quantity == 1:
                    hours = ceil(
                        (order_id.rental_return_date - order_id.rental_start_date).seconds / 3600
                    )
                    if hours < 23:
                        quantity = hours

                repeat_related_order_ids = order_id.repeat_related_order_ids.sorted('rental_start_date')
                product_ids = repeat_related_order_ids.order_line.mapped('product_id').filtered(lambda p: p.rent_ok)

                defaults.update({
                    'partner_id': order_id.partner_id.id or False,
                    'product_ids': [Command.set(product_ids.ids)],
                    'date_start': order_id.rental_start_date,
                    'date_end': order_id.rental_return_date,
                    'quantity': quantity,
                    'schedule': order_id.schedule,
                    'contract_type': order_id.contract_type,
                    'repeat_related_order_ids': [Command.set(repeat_related_order_ids.ids)],
                    'repeat': order_id.is_rental_contract,
                    'repeat_interval_day_ids': repeat_interval_day_ids,
                    'repeat_unit': repet_config.get('repeat_unit') or False,
                    'repeat_interval': repet_config.get('repeat_interval') or False,
                    'repeat_type': repet_config.get('repeat_type') or False,
                    'repeat_number': len(repeat_related_order_ids.filtered(
                        lambda o: o.rental_start_date.astimezone(
                            pytz.timezone(self.env.user.tz)
                        ).date() >= date.today()
                                  and o.state in ['draft', 'sent']
                    )),
                    'repeat_until': repet_config.get('repeat_until') or False,
                })

        # -------- recompute 12h fields from final date_start/date_end --------
        user_tz = pytz.timezone(self.env.user.tz or 'UTC')

        def _round_dt_to_allowed_grid(dt_val, prefix):
            """
            Round dt_val to the nearest allowed minute slot:
            - Uses the Selection of `<prefix>_minute` (e.g. 0, 15, 30, 45).
            - Considers candidates in the same HOUR and also
              the next/previous hour (for cases like 11:58 -> 12:00).
            Returns a datetime in local tz.
            """
            if isinstance(dt_val, str):
                dt_val = fields.Datetime.from_string(dt_val)
            if not dt_val.tzinfo:
                dt_val = dt_val.replace(tzinfo=pytz.UTC)
            dt_local = dt_val.astimezone(user_tz)

            field_name = f'{prefix}_minute'
            minute_field = self._fields.get(field_name)
            if not minute_field or not minute_field.selection:
                # No selection, just zero seconds/microseconds and return
                return dt_local.replace(second=0, microsecond=0)

            selection = minute_field.selection
            if callable(selection):
                selection = selection(self.env)

            allowed = []
            for key, _label in selection:
                if key in (False, None):
                    continue
                try:
                    allowed.append(int(key))
                except Exception:
                    continue

            if not allowed:
                return dt_local.replace(second=0, microsecond=0)

            allowed = sorted(allowed)
            first_min = allowed[0]
            last_min = allowed[-1]

            # Base dt without seconds/microseconds
            base = dt_local.replace(second=0, microsecond=0)
            minute = base.minute

            candidates = []

            # same hour candidates
            for m in allowed:
                candidates.append(base.replace(minute=m))

            # if current minute > last allowed, consider next hour + first_min
            if minute > last_min:
                candidates.append(
                    (base + timedelta(hours=1)).replace(minute=first_min)
                )

            # if current minute < first allowed, consider previous hour + last_min
            if minute < first_min:
                candidates.append(
                    (base - timedelta(hours=1)).replace(minute=last_min)
                )

            # pick candidate with minimal absolute difference in seconds
            best = min(candidates, key=lambda d: abs((d - dt_local).total_seconds()))
            return best

        def _set_12h(prefix, dt_val):
            if not dt_val:
                return
            dt_local_rounded = _round_dt_to_allowed_grid(dt_val, prefix)

            hour_24 = dt_local_rounded.hour
            minute = dt_local_rounded.minute
            ampm = 'am' if hour_24 < 12 else 'pm'
            hour_12 = hour_24 % 12 or 12

            # hour_12 field is a Selection -> use string key
            defaults[f'{prefix}_hour_12'] = str(hour_12)
            # minute field is also Selection -> use string key
            defaults[f'{prefix}_minute'] = str(minute)
            # am/pm is a Selection -> string
            defaults[f'{prefix}_ampm'] = ampm

        _set_12h('from', defaults.get('date_start'))
        _set_12h('to', defaults.get('date_end'))

        defaults['repeat'] = self._to_bool(defaults.get('repeat'))

        return defaults

    @api.model
    def create(self, vals):
        """
        Some flows create the wizard without passing 'quantity' explicitly.
        Because the DB column is NOT NULL, we must always compute it when
        date_start & date_end are available.
        """
        vals = dict(vals)  # avoid mutating caller's dict

        if not vals.get('quantity') and vals.get('date_start') and vals.get('date_end'):
            # date_start/date_end may be string or datetime; to_datetime handles both
            ds = fields.Datetime.to_datetime(vals['date_start'])
            de = fields.Datetime.to_datetime(vals['date_end'])
            delta = de - ds
            days = delta.days
            if days >= 1:
                quantity = days + 1
            else:
                hours = delta.total_seconds() / 3600.0
                quantity = round(hours, 2)
            vals['quantity'] = quantity

        return super().create(vals)

    @api.onchange('date_end', 'date_start')
    def update_quantity(self):
        if self.date_end and self.date_start:
            delta = self.date_end - self.date_start
            days = delta.days
            if days >= 1:
                quantity = days + 1
            else:
                hours = delta.total_seconds() / 3600.0
                quantity = round(hours, 2)
            self.quantity = quantity

    def action_confirm(self):
        is_update = False
        repeat_related_order_name = []
        repeat_flag = self._to_bool(self.repeat)
        old_order_ids = self.env['sale.order']
        if self.order_id and self.order_id.repeat_related_order_ids:
            is_update = True
            old_order_ids = self.order_id.repeat_related_order_ids
            repeat_related_order_ids = self.order_id.repeat_related_order_ids.filtered(
                lambda o: o.rental_start_date.astimezone(
                    pytz.timezone(self.env.user.tz)
                ).date() >= date.today() and o.state in ['draft', 'sent']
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
            'repeat_interval_day_ids': repeat_interval_day_ids
        }
        quantity = self.quantity
        schedule = self.schedule
        contract_type = self.contract_type
        order_lines = []
        for product_id in self.product_ids:
            order_lines.append(
                (0, 0, {
                    'name': product_id.name,
                    'product_id': product_id.id,
                    'product_uom_qty': quantity or 1,
                })
            )
        if self.is_delivery:
            order_lines.append((0, 0, {
                'name': self.delivery_product_id.name,
                'product_id': self.delivery_product_id.id,
                'product_uom_qty': 1,
            }))
        if self.is_tool:
            order_lines.append((0, 0, {
                'name': self.tool_product_id.name,
                'product_id': self.tool_product_id.id,
                'product_uom_qty': 1,
            }))

        if contract_type == 'free':
            for line in order_lines:
                line[2]['price_unit'] = 0

        # if self.repeat:
        if repeat_flag:
            if self.repeat_unit != 'week_day' and self.repeat_interval < 1:
                raise ValidationError(_('A repeat interval must be positive or more than zero!'))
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
            week_day_list = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
            week_day_dict = {
                'monday': 1, 'tuesday': 2, 'wednesday': 3, 'thursday': 4,
                'friday': 5, 'saturday': 6, 'sunday': 7
            }

            if self.repeat_type == 'x_times':
                if repeat_unit == 'week_day':
                    day_list = sorted(self.repeat_interval_day_ids.mapped('day_name'), key=week_day_list.index)
                    order_count = self.repeat_number
                    if len(day_list):
                        addrelativedelta = get_timedelta(1, 'day')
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
                                })
                                order_count -= 1
                            start_date = start_date + addrelativedelta
                            end_date = end_date + addrelativedelta

                        while order_count > 0:
                            for day in day_list:
                                if order_count > 0:
                                    start_day_of_order = start_date + get_timedelta(week_day_dict.get(day) - 1, 'day')
                                    end_day_of_order = end_date + get_timedelta(week_day_dict.get(day) - 1, 'day')

                                    rental_order_list.append({
                                        'partner_id': partner_id.id if partner_id else False,
                                        'rental_start_date': start_day_of_order.astimezone(
                                            pytz.timezone('UTC')
                                        ).replace(tzinfo=None),
                                        'rental_return_date': end_day_of_order.astimezone(
                                            pytz.timezone('UTC')
                                        ).replace(tzinfo=None),
                                        'is_rental_contract': True,
                                        'contract_type': contract_type,
                                        'schedule': schedule,
                                        'order_line': order_lines,
                                    })
                                order_count -= 1

                            addrelativedelta = get_timedelta(1, 'week')
                            start_date = start_date + addrelativedelta
                            end_date = end_date + addrelativedelta
                else:
                    for num in range(1, self.repeat_number + 1):
                        rental_order_list.append({
                            'partner_id': partner_id.id if partner_id else False,
                            'rental_start_date': date_start.astimezone(pytz.timezone('UTC')).replace(tzinfo=None),
                            'rental_return_date': date_end.astimezone(pytz.timezone('UTC')).replace(tzinfo=None),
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
                    day_list = sorted(self.repeat_interval_day_ids.mapped('day_name'), key=week_day_list.index)
                    if len(day_list):
                        addrelativedelta = get_timedelta(1, 'day')
                        while start_date.isoweekday() != 1:
                            if start_date.strftime('%A').lower() in day_list and end_date.date() <= repeat_until_date:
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
                                })
                            start_date = start_date + addrelativedelta
                            end_date = end_date + addrelativedelta
                        while end_date.date() <= repeat_until_date:
                            for day in day_list:
                                start_day_of_order = start_date + get_timedelta(week_day_dict.get(day) - 1, 'day')
                                end_day_of_order = end_date + get_timedelta(week_day_dict.get(day) - 1, 'day')

                                if end_day_of_order.date() <= repeat_until_date:
                                    rental_order_list.append({
                                        'partner_id': partner_id.id if partner_id else False,
                                        'rental_start_date': start_day_of_order.astimezone(
                                            pytz.timezone('UTC')).replace(tzinfo=None),
                                        'rental_return_date': end_day_of_order.astimezone(
                                            pytz.timezone('UTC')).replace(tzinfo=None),
                                        'is_rental_contract': True,
                                        'contract_type': contract_type,
                                        'schedule': schedule,
                                        'order_line': order_lines,
                                    })
                            addrelativedelta = get_timedelta(1, 'week')
                            start_date = start_date + addrelativedelta
                            end_date = end_date + addrelativedelta
                else:
                    while date_end.date() <= repeat_until_date:
                        rental_order_list.append({
                            'partner_id': partner_id.id if partner_id else False,
                            'rental_start_date': date_start.astimezone(pytz.timezone('UTC')).replace(tzinfo=None),
                            'rental_return_date': date_end.astimezone(pytz.timezone('UTC')).replace(tzinfo=None),
                            'is_rental_contract': True,
                            'contract_type': contract_type,
                            'schedule': schedule,
                            'order_line': order_lines,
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
                        if rental_order.get('rental_start_date') and rental_order.get(
                                'rental_start_date').date() > date.today():
                            new_rental_order_list.append(rental_order)
                    rental_order_list = new_rental_order_list
                rental_order = self.env['sale.order'].with_context(in_rental_app=True).create(rental_order_list)
        else:
            if is_update and self.date_start.date() < date.today():
                raise ValidationError(_('You can not update previous date order'))
            rental_order_data = {
                'partner_id': self.partner_id.id if self.partner_id else False,
                'rental_start_date': self.date_start,
                'rental_return_date': self.date_end,
                'is_rental_contract': False,
                'contract_type': contract_type,
                'schedule': schedule,
                'order_line': order_lines,
            }
            if len(repeat_related_order_name):
                rental_order_data['name'] = repeat_related_order_name[0]

            existing_orders = self.env['sale.order'].search([
                ('rental_start_date', '<', self.date_end),
                ('rental_return_date', '>', self.date_start),
                ('order_line.product_id', 'in', self.product_ids.ids),
            ])
            date_start = self.date_start.astimezone(pytz.timezone(self.env.user.tz))
            hour = date_start.hour
            if 21 <= hour or hour < 6:
                raise UserError("You cannot select a time between 9 PM and 6 AM...")

            if existing_orders:
                raise UserError('Already booked !')
            rental_order = self.env['sale.order'].with_context(in_rental_app=True).create(rental_order_data)

        rental_order.write({
            "repeat_related_order_ids": [(6, 0, rental_order.ids)],
            'repeat_setting_config': repet_setting,
            "is_rental_contract": repeat_flag,
        })

        print("repet_setting", repet_setting)

        if is_update:
            all_rental_order = (old_order_ids + rental_order).exists()
            all_rental_order.write({
                "repeat_related_order_ids": [(6, 0, all_rental_order.ids)],
                "repeat_setting_config": repet_setting,
                "is_rental_contract": repeat_flag,
            })
        return True
