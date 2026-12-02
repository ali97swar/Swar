# -*- coding: utf-8 -*-
from datetime import date, datetime, timedelta, time

from odoo import http, _, fields
from odoo.http import request
from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager

from odoo.osv import expression
from odoo.osv.expression import AND, OR
from odoo.exceptions import UserError, ValidationError
from werkzeug.urls import url_quote
import pytz

from markupsafe import Markup

from .utils import (
    get_effective_hours,
    country_flag_emoji,
    float_to_time,
    parse_hhmm,
    send_conversation_message,
    get_order_backend_link,
    get_local_tz,
)

class OnlineAppointmentPortal(CustomerPortal):

    def _get_effective_hours(self, config, selected_date):
        return get_effective_hours(config, selected_date)

    def _send_conversation_message(self, partners, message_body):
        send_conversation_message(partners, message_body)

    def _get_order_backend_link(self, order):
        return get_order_backend_link(order)

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        partner = request.env.user.partner_id
        SaleOrder = request.env['sale.order'].sudo()

        try:
            if not counters or 'appointment_count' in counters:
                domain = [
                    ('partner_id', '=', partner.id),
                    '|',
                    ('is_rental_order', '=', True),
                    ('online_appointment_session_id', '!=', False),
                ]
                values['appointment_count'] = SaleOrder.search_count(domain)
        except Exception:
            values['appointment_count'] = 0
        return values

    # ---------- internal: format time + duration ----------
    def _format_time_and_duration_for_order(self, order):
        from_time = parse_hhmm(getattr(order, 'booking_from_hour', False))
        to_time = parse_hhmm(getattr(order, 'booking_to_hour', False))

        time_str = ''
        duration_str = ''

        if from_time:
            time_str = from_time.strftime('%I:%M %p').lstrip('0')
            if to_time:
                time_str += ' - ' + to_time.strftime('%I:%M %p').lstrip('0')

        duration_hours = 0.0
        if 'duration_hours' in order._fields and order.duration_hours:
            duration_hours = float(order.duration_hours)

        total_minutes = 0

        if duration_hours:
            total_minutes = int(round(duration_hours * 60))
        elif from_time and to_time:
            bdate = order.booking_date or date.today()
            start_dt = datetime.combine(bdate, from_time)
            end_dt = datetime.combine(bdate, to_time)
            delta = end_dt - start_dt
            total_minutes = max(0, int(delta.total_seconds() / 60))

        if total_minutes > 0:
            h = total_minutes // 60
            m = total_minutes % 60
            if h and m:
                duration_str = f"{h} h {m} min"
            elif h:
                duration_str = f"{h} h"
            else:
                duration_str = f"{m} min"

        if not time_str:
            raw_from = (getattr(order, 'booking_from_hour', '') or '').strip()
            raw_to = (getattr(order, 'booking_to_hour', '') or '').strip()
            if raw_from or raw_to:
                if raw_from and raw_to:
                    time_str = f"{raw_from} - {raw_to}"
                else:
                    time_str = raw_from or raw_to

        return time_str, duration_str

    # ---------- Search helper ----------
    def _get_online_search_domain(self, search_in, search):
        domain = []
        if not search:
            return domain

        if search_in in ('all', 'reference'):
            domain = OR([domain, [('name', 'ilike', search)]])
        if search_in in ('all', 'address'):
            domain = OR([
                domain,
                [('partner_shipping_id.street', 'ilike', search)],
            ])
        return domain

    # ---------- Helpers for reschedule / cleaner change ----------
    def _get_order_duration_minutes(self, order):
        from_time = parse_hhmm(getattr(order, 'booking_from_hour', False))
        to_time = parse_hhmm(getattr(order, 'booking_to_hour', False))

        if from_time and to_time:
            start_dt = datetime.combine(date.today(), from_time)
            end_dt = datetime.combine(date.today(), to_time)
            return max(15, int((end_dt - start_dt).total_seconds() / 60.0))

        if 'duration_hours' in order._fields and order.duration_hours:
            return int(order.duration_hours * 60)

        return 120

    def _compute_slots_for_day_resched(self, config, selected_date, duration_minutes, reference_time=None):
        env = request.env

        duration_hours = float(duration_minutes or 0.0) / 60.0
        duration_td = timedelta(hours=duration_hours)

        if reference_time:
            evening_start = config.evening_start_hour or 14.0
            day_part = 'pm' if reference_time.hour >= int(evening_start) else 'am'
        else:
            day_part = 'am'

        effective = self._get_effective_hours(config, selected_date)

        if day_part == 'pm':
            start_hour = effective['evening_start']
            window_end_hour = effective['evening_end']
        else:
            start_hour = effective['morning_start']
            window_end_hour = effective['morning_end']

        hard_end_hour = window_end_hour

        slot_interval = int(config.slot_interval_minutes or 15)

        shift_start = datetime.combine(selected_date, float_to_time(start_hour))
        window_end = datetime.combine(selected_date, float_to_time(window_end_hour))
        hard_end = datetime.combine(selected_date, float_to_time(hard_end_hour))

        if window_end <= shift_start or hard_end <= shift_start:
            return []

        # Minimum notice
        min_hours = float(config.min_hours_before_slot or 0.0)
        min_start_dt = None
        if min_hours > 0:
            tz = get_local_tz()

            now_utc = fields.Datetime.now()
            now_utc = pytz.UTC.localize(now_utc)
            now_local = now_utc.astimezone(tz).replace(tzinfo=None)

            today = fields.Date.context_today(env.user)
            if selected_date == today:
                min_start_dt = now_local + timedelta(hours=min_hours)

        slots = []
        current = shift_start
        step = timedelta(minutes=slot_interval)

        while current < window_end:
            if (not min_start_dt or current >= min_start_dt):
                if current + duration_td <= hard_end:
                    slots.append({
                        'label': current.strftime('%I:%M %p').lstrip('0'),
                        'value': current.strftime('%H:%M'),
                    })

            current += step

        return slots

    def _compute_reschedule_slots_for_order(self, appointment, selected_date):

        env = request.env
        Config = env['rental.online.appointment.config'].sudo()

        config = Config.get_config() if hasattr(Config, 'get_config') else Config.search([], limit=1)

        effective = self._get_effective_hours(config, selected_date)
        morning_start = effective['morning_start']
        morning_end = effective['morning_end']
        evening_start = effective['evening_start']
        evening_end = effective['evening_end']

        try:
            interval = int(getattr(config, 'slot_interval_minutes', 60) or 60) if config else 60
        except Exception:
            interval = 60

        today = fields.Date.context_today(env.user)
        now_utc = fields.Datetime.now()
        now_local = fields.Datetime.context_timestamp(env.user, now_utc).replace(tzinfo=None)

        duration_minutes = self._get_order_duration_minutes(appointment)
        duration_td = timedelta(minutes=int(duration_minutes or 0))

        def build_range(start_f, end_f):
            slots_dt = []
            if start_f is None or end_f is None:
                return slots_dt
            if start_f >= end_f:
                return slots_dt

            start_t = float_to_time(start_f)
            end_t = float_to_time(end_f)

            cur = datetime.combine(selected_date, start_t)
            end = datetime.combine(selected_date, end_t)

            while cur < end:
                if not duration_td or cur + duration_td <= end:
                    slots_dt.append(cur)
                cur += timedelta(minutes=interval)
            return slots_dt

        all_slots_dt = []
        all_slots_dt += build_range(morning_start, morning_end)
        all_slots_dt += build_range(evening_start, evening_end)

        result = []
        for start_dt in all_slots_dt:
            if selected_date == today and start_dt <= now_local:
                continue

            value_24 = start_dt.strftime("%H:%M")
            label_12 = start_dt.strftime("%I:%M %p").lstrip('0')

            result.append({
                'value': value_24,
                'label': label_12,
                'disabled': False,
                'is_past': False,
            })

        return result

    def _get_order_interval_local(self, order):
        if not order.booking_date:
            return None, None

        from_time = parse_hhmm(order.booking_from_hour)
        to_time = parse_hhmm(order.booking_to_hour)

        if not from_time:
            return None, None

        duration_minutes = self._get_order_duration_minutes(order)
        start_dt = datetime.combine(order.booking_date, from_time)
        if to_time:
            end_dt = datetime.combine(order.booking_date, to_time)
        else:
            end_dt = start_dt + timedelta(minutes=duration_minutes)

        return start_dt, end_dt

    def _filter_cleaners_on_leave_portal(self, cleaners, start_dt, end_dt):
        if not cleaners or not start_dt:
            return cleaners

        Leave = request.env['hr.leave'].sudo()
        date_only = start_dt.date()

        leaves = Leave.search([
            ('employee_id', 'in', cleaners.ids),
            ('state', '=', 'validate'),
            ('request_date_from', '<=', date_only),
            ('request_date_to', '>=', date_only),
        ])

        busy_ids = set(leaves.mapped('employee_id').ids)
        return cleaners.filtered(lambda e: e.id not in busy_ids)

    def _filter_cleaners_on_orders_portal(self, cleaners, start_dt, end_dt, ignore_order=None):
        if not cleaners or not start_dt or not end_dt:
            return cleaners

        env = request.env
        company = env.company

        tz = get_local_tz()

        start_utc = tz.localize(start_dt).astimezone(pytz.UTC).replace(tzinfo=None)
        end_utc = tz.localize(end_dt).astimezone(pytz.UTC).replace(tzinfo=None)

        start_utc_s = fields.Datetime.to_string(start_utc)
        end_utc_s = fields.Datetime.to_string(end_utc)

        SaleOrder = env['sale.order'].sudo()
        Config = env['rental.online.appointment.config'].sudo()

        config = Config.get_config() if hasattr(Config, 'get_config') else Config.search([], limit=1)
        state_filter = getattr(config, 'slot_order_state_filter', 'confirmed_only') if config else 'confirmed_only'
        if state_filter == 'draft_and_confirmed':
            blocking_states = ['draft', 'sent', 'sale', 'done']
        else:
            blocking_states = ['sale', 'done']

        domain = [
            ('company_id', '=', company.id),
            ('state', 'in', blocking_states),
            ('is_rental_order', '=', True),
            ('rental_start_date', '<', end_utc_s),
            ('rental_return_date', '>', start_utc_s),
            ('order_line.product_id.employee_id', 'in', cleaners.ids),
        ]
        if ignore_order:
            domain.append(('id', '!=', ignore_order.id))

        overlapping = SaleOrder.search(domain)

        if not overlapping:
            return cleaners

        busy_emp_ids = overlapping.mapped('order_line.product_id.employee_id').ids

        return cleaners.filtered(lambda e: e.id not in busy_emp_ids)

    def _notify_admin_portal_change(self, order, msg_body, summary=None):
        if not order:
            return

        env = request.env

        config = env["rental.online.appointment.config"].sudo().search([], limit=1)

        notify_users = config.change_order_notify_user_ids if config else env["res.users"]
        notify_partners = notify_users.mapped("partner_id")

        record_url = self._get_order_backend_link(order)
        parts = []

        if summary:
            parts.append(Markup("<p><strong>%s</strong></p>") % summary)

        if msg_body:
            parts.append(Markup("<p>%s</p>") % msg_body)

        parts.append(Markup(_(
            "<p>Order: <strong>%(name)s</strong> — Customer: <strong>%(customer)s</strong>.</p>",
            name=order.name or "",
            customer=order.partner_id.display_name or "",
        )))
        parts.append(Markup("<p><a href='%s'>View the order</a></p>") % record_url)

        body = Markup("").join(parts)

        if notify_partners:
            self._send_conversation_message(notify_partners, body)

    def _country_flag_emoji(self, country_code):
        return country_flag_emoji(country_code)

    def _portal_check_cleaners_available_for_interval(self, appointment, cleaners, start_dt, end_dt):
        if not cleaners or not start_dt or not end_dt:
            return

        env = request.env
        company = env.company

        tz = get_local_tz()

        start_utc = tz.localize(start_dt).astimezone(pytz.UTC).replace(tzinfo=None)
        end_utc = tz.localize(end_dt).astimezone(pytz.UTC).replace(tzinfo=None)

        start_utc_s = fields.Datetime.to_string(start_utc)
        end_utc_s = fields.Datetime.to_string(end_utc)

        SaleOrder = env['sale.order'].sudo()
        Config = env['rental.online.appointment.config'].sudo()

        config = Config.get_config() if hasattr(Config, 'get_config') else Config.search([], limit=1)
        state_filter = getattr(config, 'slot_order_state_filter', 'confirmed_only') if config else 'confirmed_only'
        if state_filter == 'draft_and_confirmed':
            blocking_states = ['draft', 'sent', 'sale', 'done']
        else:
            blocking_states = ['sale', 'done']

        domain = [
            ('company_id', '=', company.id),
            ('state', 'in', blocking_states),
            ('is_rental_order', '=', True),
            ('rental_start_date', '<', end_utc_s),
            ('rental_return_date', '>', start_utc_s),
            ('order_line.product_id.employee_id', 'in', cleaners.ids),
            ('id', '!=', appointment.id),
        ]

        overlapping = SaleOrder.search(domain, limit=1)
        if overlapping:
            raise UserError(_(
                "The selected time is no longer available because one of your cleaners "
                "is already booked in order %s. Please choose another time."
            ) % (overlapping.name or overlapping.display_name))

    # ---------- Portal - My Appointments list ----------
    @http.route(['/my/appointments-booking', '/my/appointments-booking/page/<int:page>'], type='http', auth="user", website=True)
    def portal_my_appointments(self, page=1, date_begin=None, date_end=None, sortby=None, search=None, search_in='all', status=None, filterby=None, **kw):
        values = self._prepare_portal_layout_values()
        SaleOrder = request.env['sale.order'].sudo()
        partner = request.env.user.partner_id

        # ----------------------------------------------------
        # Searchbar config
        # ----------------------------------------------------
        searchbar_inputs = {
            'all':      {'label': _("Search in all"), 'input': 'all'},
            'name':     {'label': _("Reference"),     'input': 'name'},
            'customer': {'label': _("Customer"),      'input': 'customer'},
        }

        searchbar_sortings = {
            'date_desc': {
                'label': _("Date (newest)"),
                'order': "booking_date desc, id desc",
            },
            'date_asc': {
                'label': _("Date (oldest)"),
                'order': "booking_date asc, id asc",
            },
            'name': {
                'label': _("Reference"),
                'order': "name desc",
            },
        }

        # ONLY 2 filters: upcoming + all
        today = fields.Date.today()
        now_dt = fields.Datetime.now()
        searchbar_filters = {
            'upcoming': {
                'label': _("Upcoming"),
                # future bookings, not cancelled
                'domain': [
                    '|',
                        ('booking_date', '>=', today),
                        ('rental_start_date', '>=', now_dt),
                    ('state', '!=', 'cancel'),
                ],
            },
            'all': {
                'label': _("All"),
                'domain': [],
            },
        }

        # ----------------------------------------------------
        # Resolve status/filterby
        # ----------------------------------------------------
        status = status or filterby or 'upcoming'
        if status not in searchbar_filters:
            status = 'upcoming'
        filterby = status

        if not sortby:
            sortby = 'date_desc'
        order = searchbar_sortings[sortby]['order']

        # ----------------------------------------------------
        # Base domain: this partner's appointments
        # ----------------------------------------------------
        domain = [
            ('partner_id', '=', partner.id),
            '|', ('is_rental_order', '=', True),
                 ('online_appointment_session_id', '!=', False),
        ]
        domain = expression.AND([domain, searchbar_filters[filterby]['domain']])

        # ----------------------------------------------------
        # Date range (if you still use it)
        # ----------------------------------------------------
        if date_begin and date_end:
            domain = expression.AND([
                domain,
                [('booking_date', '>=', date_begin),
                 ('booking_date', '<=', date_end)]
            ])

        # ----------------------------------------------------
        # Search
        # ----------------------------------------------------
        if search:
            search_domain = []
            if search_in in ('all', 'name'):
                search_domain = expression.OR([search_domain, [('name', 'ilike', search)]])
            if search_in in ('all', 'customer'):
                search_domain = expression.OR([search_domain, [('partner_id.name', 'ilike', search)]])
            domain = expression.AND([domain, search_domain])

        # ----------------------------------------------------
        # Pager + fetch
        # ----------------------------------------------------
        appointments_count = SaleOrder.search_count(domain)
        pager = portal_pager(
            url="/my/appointments-booking",
            total=appointments_count,
            page=page,
            step=self._items_per_page,
            url_args={
                'sortby': sortby,
                'search': search,
                'search_in': search_in,
                'status': status,
                'date_begin': date_begin,
                'date_end': date_end,
            },
        )

        appointments = SaleOrder.search(
            domain,
            order=order,
            limit=self._items_per_page,
            offset=pager['offset'],
        )

        # ----------------------------------------------------
        # Time + duration (you already have helpers – keep them)
        # ----------------------------------------------------
        time_display_map = {}
        duration_display_map = {}

        for appt in appointments:
            # assuming you already have something like this;
            # keep your existing implementation
            time_label, duration_label = self._format_time_and_duration_for_order(appt)
            time_display_map[appt.id] = time_label
            duration_display_map[appt.id] = duration_label

        values.update({
            'appointments': appointments,
            'page_name': 'appointment',
            'pager': pager,
            'searchbar_inputs': searchbar_inputs,
            'searchbar_sortings': searchbar_sortings,
            'searchbar_filters': searchbar_filters,
            'search_in': search_in,
            'sortby': sortby,
            'search': search,
            'status': status,
            'filterby': filterby,
            'date_begin': date_begin,
            'date_end': date_end,
            'time_display_map': time_display_map,
            'duration_display_map': duration_display_map,
        })
        return request.render("swar_online_appointment.portal_my_appointments", values)

    # ---------- Portal - Appointment detail ----------
    @http.route(['/my/appointments-booking/<int:order_id>'], type='http', auth="user", website=True)
    def portal_my_appointment_detail(self, order_id, **kwargs):
        SaleOrder = request.env['sale.order'].sudo()
        order = SaleOrder.browse(order_id).exists()
        if not order:
            return request.redirect('/my/appointments-booking')

        if order.partner_id != request.env.user.partner_id:
            return request.redirect('/my/appointments-booking')

        booking_time_display, duration_display = self._format_time_and_duration_for_order(order)

        values = {
            'appointment': order,
            'booking_time_display': booking_time_display,
            'duration_display': duration_display,
        }

        return request.render('swar_online_appointment.portal_my_appointment_detail', values)

    # ---------- Portal - Cancel booking ----------
    @http.route(['/my/appointments-booking/<int:appointment_id>/cancel'], type='http', auth="user", website=True,
                csrf=True)
    def portal_my_appointment_cancel(self, appointment_id, **post):
        SaleOrder = request.env['sale.order'].sudo()
        partner = request.env.user.partner_id

        appointment = SaleOrder.search([
            ('id', '=', appointment_id),
            ('partner_id', '=', partner.id),
            '|',
            ('is_rental_order', '=', True),
            ('online_appointment_session_id', '!=', False),
        ], limit=1)
        if not appointment:
            return request.redirect('/my/appointments-booking')

        now = fields.Datetime.now()
        start_dt = appointment._get_online_appointment_start()
        hours_before = float(appointment._get_cancellation_config_hours() or 0.0)
        eligible = True
        if hours_before and start_dt:
            delta_hours = (start_dt - now).total_seconds() / 3600.0
            eligible = bool(delta_hours >= hours_before)

        try:
            appointment.action_online_appointment_cancel()
        except UserError as e:
            msg = url_quote(e.name or (e.args and e.args[0]) or "")
            return request.redirect('/my/appointments-booking/%s?message=%s' % (appointment.id, msg))

        if hours_before:
            if eligible:
                msg_body = _(
                    "Customer cancelled this online booking from the portal. "
                    "Policy: eligible (>= %(hours)s hours before visit). Refund handling is outside Odoo.",
                    hours=hours_before,
                )
                user_msg = _("Your booking has been cancelled", hours=hours_before)
            else:
                msg_body = _(
                    "Customer cancelled this online booking from the portal. "
                    "Policy: NOT eligible (< %(hours)s hours before visit). Refund handling is outside Odoo.",
                    hours=hours_before,
                )
                user_msg = _("Your booking has been cancelled", hours=hours_before)
        else:
            msg_body = _("Customer cancelled this online booking from the portal. Refund handling is outside Odoo.")
            user_msg = _("Your booking has been cancelled.")

        self._notify_admin_portal_change(appointment, msg_body, summary=_("Booking cancelled from portal"))

        msg = url_quote(user_msg)
        return request.redirect('/my/appointments-booking/%s?message=%s' % (appointment.id, msg))

    # ---------- Portal - Reschedule booking ----------
    @http.route(['/my/appointments-booking/<int:appointment_id>/reschedule'], type='http', auth="user", website=True, csrf=True)
    def portal_my_appointment_reschedule(self, appointment_id, **post):
        SaleOrder = request.env['sale.order'].sudo()
        Employee = request.env['hr.employee'].sudo()
        Country = request.env['res.country'].sudo()

        partner = request.env.user.partner_id

        appointment = SaleOrder.search([
            ('id', '=', appointment_id),
            ('partner_id', '=', partner.id),
            '|',
            ('is_rental_order', '=', True),
            ('online_appointment_session_id', '!=', False),
        ], limit=1)
        if not appointment:
            return request.redirect('/my/appointments-booking')

        is_recurring = bool(getattr(appointment, 'is_rental_contract', False))
        if not is_recurring:
            rr = getattr(appointment, 'repeat_related_order_ids', request.env['sale.order'].sudo())
            if rr and len(rr) > 1:
                is_recurring = True

        if is_recurring:
            msg = url_quote(_(
                "This booking is part of a recurring contract. "
                "Please contact us if you need to change the schedule."
            ))
            return request.redirect('/my/appointments-booking/%s?message=%s' % (appointment.id, msg))

        current_cleaners = Employee.browse()
        rental_lines = appointment.order_line.filtered(
            lambda l: getattr(l, 'is_rental', False)
                      and l.product_id
                      and l.product_id.employee_id
        )
        if rental_lines:
            current_cleaners = rental_lines.mapped('product_id.employee_id')

        if request.httprequest.method == 'POST':
            new_date_str = (post.get('new_date') or '').strip()
            new_from = (post.get('new_from_hour') or '').strip()

            if not new_date_str or not new_from:
                msg = url_quote(_("Please select a date and a time slot."))
                return request.redirect('/my/appointments-booking/%s/reschedule?message=%s' % (appointment.id, msg))

            try:
                new_date = fields.Date.from_string(new_date_str)
            except Exception:
                msg = url_quote(_("Invalid date."))
                return request.redirect('/my/appointments-booking/%s/reschedule?message=%s' % (appointment.id, msg))

            valid_slots = self._compute_reschedule_slots_for_order(appointment, new_date)
            valid_times = {s.get('value') for s in valid_slots if s.get('value')}
            if new_from not in valid_times:
                msg = url_quote(_("Selected time is no longer available. Please choose another slot."))
                return request.redirect('/my/appointments-booking/%s/reschedule?message=%s' % (appointment.id, msg))

            try:
                hhmm = new_from[:5]
                start_time = datetime.strptime(hhmm, "%H:%M").time()
                new_start_dt = datetime.combine(new_date, start_time)
            except Exception:
                msg = url_quote(_("Invalid time format."))
                return request.redirect('/my/appointments-booking/%s/reschedule?message=%s' % (appointment.id, msg))

            if new_start_dt <= fields.Datetime.now():
                msg = url_quote(_("New visit must be in the future."))
                return request.redirect('/my/appointments-booking/%s/reschedule?message=%s' % (appointment.id, msg))

            duration_min = self._get_order_duration_minutes(appointment)
            new_end_dt = new_start_dt + timedelta(minutes=duration_min)
            new_to = new_end_dt.strftime("%H:%M")

            try:
                self._portal_check_cleaners_available_for_interval(appointment, current_cleaners, new_start_dt, new_end_dt)
            except UserError as e:
                msg = url_quote(e.name or (e.args and e.args[0]) or "")
                return request.redirect(
                    '/my/appointments-booking/%s/reschedule?message=%s'
                    % (appointment.id, msg)
                )

            env = request.env
            tz_name = (
                    env.context.get('tz')
                    or env.user.tz
                    or 'Asia/Bahrain'
            )
            try:
                tz = pytz.timezone(tz_name)
            except Exception:
                tz = pytz.timezone('Asia/Bahrain')

            start_utc = tz.localize(new_start_dt).astimezone(pytz.UTC).replace(tzinfo=None)
            end_utc = tz.localize(new_end_dt).astimezone(pytz.UTC).replace(tzinfo=None)

            start_utc_s = fields.Datetime.to_string(start_utc)
            end_utc_s = fields.Datetime.to_string(end_utc)

            if appointment._online_appointment_has_paid_invoice():
                msg_body = _(
                    "Customer requested to reschedule this booking from the portal "
                    "to %(date)s at %(time)s (duration unchanged).",
                    date=new_date_str,
                    time=new_from,
                )
                self._notify_admin_portal_change(appointment, msg_body, summary=_("Reschedule request from portal"))
                msg = url_quote(_("Your reschedule request has been sent. We will contact you to confirm."))
                return request.redirect('/my/appointments-booking/%s?message=%s' % (appointment.id, msg))

            try:
                appointment._check_online_appointment_reschedule_allowed()
            except UserError as e:
                msg = url_quote(e.name or (e.args and e.args[0]) or "")
                return request.redirect('/my/appointments-booking/%s/reschedule?message=%s' % (appointment.id, msg))

            appointment.write({
                'booking_date': new_date,
                'booking_from_hour': new_from,
                'booking_to_hour': new_to,
                'rental_start_date': start_utc_s,
                'rental_return_date': end_utc_s,
                'online_appointment_reminder_sent': False,
            })

            appointment.message_post(body=_(
                "Customer rescheduled this booking from the portal to %(date)s %(time)s "
                "(portal).",
                date=new_date_str,
                time=new_from,
            ))

            msg_body = _(
                "Customer rescheduled this online booking from the portal "
                "to <strong>%(date)s</strong> at <strong>%(time)s</strong> "
                "(duration unchanged).",
                date=new_date_str,
                time=new_from,
            )
            self._notify_admin_portal_change(appointment, msg_body, summary=_("Booking rescheduled from portal"))

            msg = url_quote(_("Your booking has been rescheduled."))
            return request.redirect('/my/appointments-booking/%s?message=%s' % (appointment.id, msg))

        # ---------- GET => show form with date + slots ----------
        selected_date_str = request.params.get('new_date')
        if selected_date_str:
            try:
                selected_date = fields.Date.from_string(selected_date_str)
            except Exception:
                selected_date = appointment.booking_date or fields.Date.today()
        else:
            selected_date = appointment.booking_date or fields.Date.today()

        booking_time_display, duration_display = self._format_time_and_duration_for_order(appointment)
        duration_min = self._get_order_duration_minutes(appointment)

        raw_slots = self._compute_reschedule_slots_for_order(appointment, selected_date)
        current_from = (appointment.booking_from_hour or '').strip()[:5]

        country_flags = {}
        if current_cleaners:
            country_ids = current_cleaners.mapped('country_id').ids
            for c in Country.browse(country_ids):
                country_flags[c.id] = self._country_flag_emoji(c.code or '')

        Config = request.env['rental.online.appointment.config'].sudo()
        config = Config.get_config()
        min_hours_before_slot = float(getattr(config, 'min_hours_before_slot', 0.0) or 0.0)

        now_utc = fields.Datetime.now()
        cutoff_utc = now_utc + timedelta(hours=min_hours_before_slot) if min_hours_before_slot else now_utc

        tz_name = (
                request.env.context.get('tz')
                or request.env.user.tz
                or 'Asia/Bahrain'
        )
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Bahrain')

        slots = []
        for raw in (raw_slots or []):
            if isinstance(raw, dict):
                val = raw.get('value') or raw.get('from') or raw.get('start') or ''
                label = raw.get('label') or val
                base_disabled = bool(
                    raw.get('disabled')
                    or raw.get('is_unavailable')
                    or raw.get('full')
                    or raw.get('is_past')
                )
            else:
                val = str(raw)
                label = val
                base_disabled = False

            if not val:
                continue

            hhmm = val[:5]
            try:
                start_t = datetime.strptime(hhmm, "%H:%M").time()
            except Exception:
                slots.append({
                    'value': val,
                    'label': label,
                    'disabled': True,
                    'is_current': False,
                })
                continue

            start_dt_local = datetime.combine(selected_date, start_t)
            end_dt_local = start_dt_local + timedelta(minutes=duration_min)

            start_dt_utc = tz.localize(start_dt_local).astimezone(pytz.UTC).replace(tzinfo=None)
            if start_dt_utc < cutoff_utc:
                continue

            disabled = base_disabled
            if not disabled and current_cleaners:
                avail = self._filter_cleaners_on_leave_portal(
                    current_cleaners, start_dt_local, end_dt_local
                )
                avail = self._filter_cleaners_on_orders_portal(
                    avail, start_dt_local, end_dt_local, ignore_order=appointment
                )
                if set(avail.ids) != set(current_cleaners.ids):
                    disabled = True

            if disabled:
                continue

            if val == current_from:
                continue

            slots.append({
                'value': val,
                'label': label,
                'disabled': False,
                'is_current': False,
            })

        values = {
            'appointment': appointment,
            'booking_time_display': booking_time_display,
            'duration_display': duration_display,
            'today': fields.Date.today(),
            'selected_date': selected_date,
            'slots': slots,
            'current_from': current_from,
            'current_cleaners': current_cleaners,
            'country_flags': country_flags,
        }
        return request.render('swar_online_appointment.portal_my_appointment_reschedule', values)

    # ---------- Portal - Change cleaner ----------
    @http.route(['/my/appointments-booking/<int:appointment_id>/change-cleaner'], type='http', auth="user", website=True, csrf=True)
    def portal_my_appointment_change_cleaner(self, appointment_id, **post):
        SaleOrder = request.env['sale.order'].sudo()
        Employee = request.env['hr.employee'].sudo()
        Config = request.env['rental.online.appointment.config'].sudo()
        ScheduleMap = request.env['rental.schedule.city.map'].sudo()
        CityArea = request.env['rental.city.area'].sudo()
        ProductTmpl = request.env['product.template'].sudo()
        Product = request.env['product.product'].sudo()
        Country = request.env['res.country'].sudo()

        partner = request.env.user.partner_id

        appointment = SaleOrder.search([
            ('id', '=', appointment_id),
            ('partner_id', '=', partner.id),
            '|',
            ('is_rental_order', '=', True),
            ('online_appointment_session_id', '!=', False),
        ], limit=1)
        if not appointment:
            return request.redirect('/my/appointments-booking')

        # ----- CURRENT CLEANERS FROM ORDER (like wizard, via rental lines) -----
        current_cleaners = Employee.browse()
        rental_lines = appointment.order_line.filtered(
            lambda l: getattr(l, 'is_rental', False)
                      and l.product_id
                      and l.product_id.employee_id
        )
        if rental_lines:
            current_cleaners = rental_lines.mapped('product_id.employee_id')

        def _check_employee_availability(employee, order, exclude_orders=None):
            if not employee or not order.rental_start_date or not order.rental_return_date:
                return

            exclude_ids = [order.id]
            if exclude_orders:
                if hasattr(exclude_orders, 'ids'):
                    exclude_ids += exclude_orders.ids
                else:
                    exclude_ids += list(exclude_orders)

            # On leave
            on_leave = request.env['hr.leave'].sudo().search_count([
                ('employee_id', '=', employee.id),
                ('state', '=', 'validate'),
                ('date_from', '<=', order.rental_return_date),
                ('date_to', '>=', order.rental_start_date),
            ])
            if on_leave:
                raise ValidationError(_("Cleaner %s is on leave during this period.") % employee.name)

            # Overlapping rental orders
            overlapping = request.env['sale.order'].sudo().search([
                ('id', 'not in', exclude_ids),
                ('is_rental_order', '=', True),
                ('state', 'not in', ['cancel']),
                ('rental_start_date', '<', order.rental_return_date),
                ('rental_return_date', '>', order.rental_start_date),
                ('order_line.product_id.employee_id', '=', employee.id),
            ])
            if overlapping:
                raise ValidationError(
                    _("Cleaner %s is already assigned on overlapping orders: %s")
                    % (employee.name, ", ".join(overlapping.mapped('name')))
                )

        def _update_related_invoice_lines_product(so_line, old_product, new_product):
            if not so_line or not new_product:
                return

            cr = request.env.cr
            cr.execute("""
                SELECT invoice_line_id
                FROM sale_order_line_invoice_rel
                WHERE order_line_id = %s
            """, (so_line.id,))
            rows = cr.fetchall()
            invoice_line_ids = [r[0] for r in rows]

            if not invoice_line_ids:
                return

            inv_lines = request.env['account.move.line'].sudo().browse(invoice_line_ids)
            if not inv_lines:
                return

            for line in inv_lines:
                move = line.move_id
                old_label = line.name or ''
                old_name = old_product.display_name or old_product.name or ''
                new_name = new_product.display_name or new_product.name or ''

                line.write({
                    'product_id': new_product.id,
                    'name': new_name or old_label,
                })

                move.message_post(
                    body=_(
                        "Cleaner on invoice line '%s' changed from %s to %s "
                        "(Sales Order %s, line '%s') by %s (portal)."
                    ) % (
                             old_label,
                             old_name,
                             new_name,
                             so_line.order_id.name or '',
                             so_line.name or '',
                             request.env.user.name,
                         )
                )

        # ---------- POST => APPLY CLEANER CHANGE DIRECTLY ----------
        if request.httprequest.method == 'POST':
            new_cleaner_id = int(post.get('new_cleaner_id') or 0)
            current_cleaner_id = int(post.get('current_cleaner_id') or 0)

            if not new_cleaner_id:
                msg = url_quote(_("Please select a cleaner."))
                return request.redirect(
                    '/my/appointments-booking/%s/change-cleaner?message=%s'
                    % (appointment.id, msg)
                )

            current_cleaner = Employee.browse(current_cleaner_id) if current_cleaner_id else Employee.browse()
            new_cleaner = Employee.browse(new_cleaner_id)

            if not new_cleaner or not new_cleaner.exists():
                msg = url_quote(_("Selected cleaner not found."))
                return request.redirect(
                    '/my/appointments-booking/%s/change-cleaner?message=%s'
                    % (appointment.id, msg)
                )

            # find source_line = current cleaner line
            source_line = appointment.order_line.filtered(
                lambda l: getattr(l, 'is_rental', False)
                          and l.product_id
                          and l.product_id.employee_id
                          and (not current_cleaner or l.product_id.employee_id.id == current_cleaner.id)
            )[:1]

            if not source_line:
                msg = url_quote(_("Could not find a cleaner line for this booking."))
                return request.redirect(
                    '/my/appointments-booking/%s/change-cleaner?message=%s'
                    % (appointment.id, msg)
                )

            new_product = Product.search([
                ('employee_id', '=', new_cleaner.id),
                ('rent_ok', '=', True),
                ('employee_id.is_cleaner', '!=', False),
            ], limit=1)

            if not new_product:
                msg = url_quote(_("The selected cleaner has no rental product configured."))
                return request.redirect(
                    '/my/appointments-booking/%s/change-cleaner?message=%s'
                    % (appointment.id, msg)
                )

            old_product = source_line.product_id
            old_cleaner_name = old_product.display_name or ''
            line_name = source_line.name or ''
            new_cleaner_name = new_product.display_name or ''
            cleaner_label = new_cleaner.name

            _check_employee_availability(new_cleaner, appointment)

            source_line.sudo().write({
                'product_id': new_product.id,
                'is_rental': True,
                'name': cleaner_label,
            })

            # update related invoice lines
            _update_related_invoice_lines_product(source_line, old_product, new_product)

            # log on order
            appointment.message_post(
                body=_(
                    "Cleaner on line '%s' changed from %s to '%s' by %s (portal)."
                ) % (line_name, old_cleaner_name, new_cleaner_name, request.env.user.name)
            )

            msg_body = _(
                "Customer changed the cleaner on this online booking "
                "from <strong>%(old)s</strong> to <strong>%(new)s</strong>.",
                old=old_cleaner_name,
                new=new_cleaner_name,
            )
            self._notify_admin_portal_change(appointment, msg_body=msg_body, summary=_("Cleaner change from portal"))

            msg = url_quote(_("Cleaner has been changed successfully."))
            return request.redirect('/my/appointments-booking/%s?message=%s' % (appointment.id, msg))


        # ---------- GET => steps (same as before, only for selection UI) ----------

        booking_time_display, duration_display = self._format_time_and_duration_for_order(appointment)
        start_dt, end_dt = self._get_order_interval_local(appointment)
        config = Config.get_config()
        company = request.env.company

        # STEP 1: select which cleaner to change (if multiple)
        selected_current_cleaner_id = int(request.params.get('current_cleaner_id') or 0)
        selected_current_cleaner = Employee.browse()
        if current_cleaners:
            if len(current_cleaners) == 1 and not selected_current_cleaner_id:
                selected_current_cleaner = current_cleaners[0]
            elif selected_current_cleaner_id:
                selected_current_cleaner = current_cleaners.filtered(
                    lambda c: c.id == selected_current_cleaner_id
                )[:1]

        # Flags for current cleaners
        country_flags = {}
        current_country_ids = current_cleaners.mapped('country_id').ids
        if current_country_ids:
            for c in Country.browse(current_country_ids):
                country_flags[c.id] = self._country_flag_emoji(c.code or '')

        if current_cleaners and len(current_cleaners) > 1 and not selected_current_cleaner:
            values = {
                'step': 'select_current',
                'appointment': appointment,
                'booking_time_display': booking_time_display,
                'duration_display': duration_display,
                'current_cleaners': current_cleaners,
                'country_flags': country_flags,
            }
            return request.render(
                'swar_online_appointment.portal_my_appointment_cleaner_change', values
            )

        # STEP 2: select new cleaner (same filtering logic as /online-appointment/cleaners)
        domain = [
            ('company_id', '=', company.id),
            ('is_cleaner', '=', True),
            ('active', '=', True),
        ]

        preferred_schedule = False
        if config and config.use_location_based_schedule:
            partner_addr = appointment.partner_shipping_id or appointment.partner_id
            base_domain = [('company_id', '=', company.id)]
            mapping = False
            area = False

            if hasattr(partner_addr, 'city_area_id') and partner_addr.city_area_id:
                area = partner_addr.city_area_id
            elif partner_addr.city:
                area = CityArea.search(
                    [
                        ('name', 'ilike', partner_addr.city),
                        ('company_id', 'in', [False, company.id]),
                    ],
                    order='id',
                    limit=1,
                )

            if area:
                mapping = ScheduleMap.search(
                    base_domain + [('city_ids', 'in', area.id)],
                    order='sequence',
                    limit=1,
                )

            if not mapping and partner_addr.state_id:
                mapping = ScheduleMap.search(
                    base_domain + [('state_id', '=', partner_addr.state_id.id)],
                    order='sequence',
                    limit=1,
                )

            if mapping:
                preferred_schedule = mapping.schedule

        if preferred_schedule:
            domain.append(('schedule', '=', preferred_schedule))

        cleaners = Employee.search(domain, order='name')

        # Keep only cleaners that have a linked product template (same as cleaners step)
        if cleaners:
            grouped = ProductTmpl.read_group(
                [('employee_id', 'in', cleaners.ids)],
                ['employee_id'],
                ['employee_id'],
            )
            employee_ids_with_product = {
                rec['employee_id'][0]
                for rec in grouped
                if rec.get('employee_id')
            }
            cleaners = cleaners.filtered(lambda e: e.id in employee_ids_with_product)

        if start_dt and end_dt:
            cleaners = self._filter_cleaners_on_leave_portal(cleaners, start_dt, end_dt)
            cleaners = self._filter_cleaners_on_orders_portal(
                cleaners, start_dt, end_dt, ignore_order=appointment
            )

        # EXCLUDE CURRENT CLEANERS FROM SELECTION LIST
        if current_cleaners:
            cleaners = cleaners - current_cleaners
        if selected_current_cleaner:
            cleaners = cleaners - selected_current_cleaner

        # Schedule labels + flags (same as cleaners step)
        schedule_field = Employee._fields.get('schedule')
        schedule_labels = dict(schedule_field.selection) if schedule_field and schedule_field.selection else {}

        all_country_ids = list(set(
            (cleaners.mapped('country_id').ids or [])
            + (current_cleaners.mapped('country_id').ids or [])
        ))
        country_flags = {}
        if all_country_ids:
            for c in Country.browse(all_country_ids):
                country_flags[c.id] = self._country_flag_emoji(c.code or '')

        values = {
            'step': 'select_new',
            'appointment': appointment,
            'booking_time_display': booking_time_display,
            'duration_display': duration_display,
            'current_cleaners': current_cleaners,
            'selected_current_cleaner': selected_current_cleaner,
            'cleaners': cleaners,
            'schedule_labels': schedule_labels,
            'country_flags': country_flags,
        }
        return request.render(
            'swar_online_appointment.portal_my_appointment_cleaner_change', values
        )
