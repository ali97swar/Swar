# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from datetime import datetime, timedelta, time
import pytz
from markupsafe import Markup

from odoo import http, fields, _
from odoo.exceptions import UserError
from odoo.http import request

from .utils import (
    get_effective_hours,
    country_flag_emoji,
    float_to_time,
    parse_hhmm,
    send_conversation_message,
    get_order_backend_link,
    get_local_tz,
)

import logging

_logger = logging.getLogger(__name__)

SESSION_KEY = "swar_online_appointment_flow"


def _get_flow():
    return dict(request.session.get(SESSION_KEY) or {})


def _set_flow(flow):
    request.session[SESSION_KEY] = flow
    request.session.modified = True


class OnlineAppointmentController(http.Controller):

    def _get_effective_hours(self, config, selected_date):
        return get_effective_hours(config, selected_date)

    # ------------------------------------------------------------
    # Step 1 - Date & Time
    # ------------------------------------------------------------
    @http.route(['/online-appointment'], type='http', auth='public', website=True, methods=['GET'])
    def online_appointment(self, **get):
        env = request.env
        config = env['rental.online.appointment.config'].sudo().get_config()

        today = fields.Date.context_today(env.user)
        today_str = today.strftime('%Y-%m-%d')

        flow = _get_flow()

        date_str = get.get('date') or flow.get('date') or today_str
        duration_hours = int(get.get('duration_hours') or flow.get('duration_hours') or 4)
        # Only 4h or 8h bookings are allowed; snap anything else to 4h.
        duration_hours = duration_hours if duration_hours in (4, 8) else 4
        duration_str = str(duration_hours)
        day_part = get.get('day_part') or flow.get('day_part') or 'am'
        visit_type = get.get('visit_type') or flow.get('visit_type') or 'single'

        try:
            selected_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except Exception:
            selected_date = today
            date_str = today_str

        slots = self._compute_slots_for_day(config, selected_date, duration_hours, day_part)

        week_days = env['week.days'].sudo().search([], order='id')

        Wizard = env['sale.rental.order.create.wizard']
        repeat_unit_selection = Wizard._fields.get('repeat_unit').selection or []

        values = {
            'config': config,
            'date_str': date_str,
            'today_str': today_str,
            'duration_str': duration_str,
            'duration_hours': duration_hours,
            'day_part': day_part,
            'visit_type': visit_type,
            'slots': slots,
            # 'duration_options': [str(i) for i in range(1, 9)],
            'duration_options': [4, 8],
            'week_days': week_days,
            'repeat_unit_selection': repeat_unit_selection,
        }
        return request.render('swar_online_appointment.online_appointment_page', values)

    @http.route('/online-appointment/slots', type='json', auth='public', website=True)
    def online_appointment_slots(self, date, duration_hours, day_part, **kwargs):
        env = request.env
        config = env['rental.online.appointment.config'].sudo().get_config()

        try:
            duration = int(duration_hours)
        except Exception:
            duration = 4
        # Only 4h or 8h bookings are allowed; snap anything else to 4h.
        if duration not in (4, 8):
            duration = 4

        try:
            selected_date = datetime.strptime(date, '%Y-%m-%d').date()
        except Exception:
            selected_date = fields.Date.context_today(env.user)

        slots = self._compute_slots_for_day(config, selected_date, duration, day_part or 'am')
        return {'slots': slots}

    @http.route('/online-appointment/step1/save', type='json', auth='public', website=True)
    def online_appointment_step1_save(self, **payload):
        flow = _get_flow()

        flow['date'] = payload.get('date')
        # Only 4h or 8h bookings are allowed; snap anything else to 4h.
        _dur = int(payload.get('duration_hours') or 4)
        flow['duration_hours'] = _dur if _dur in (4, 8) else 4
        flow['day_part'] = payload.get('day_part') or 'am'
        flow['visit_type'] = 'single'
        flow['selected_time'] = payload.get('selected_time')

        flow.pop('cleaner_ids', None)

        flow['repeat_unit'] = False
        flow['repeat_interval'] = 0
        flow['repeat_type'] = False
        flow['repeat_until'] = False
        flow['repeat_number'] = 0
        flow['repeat_interval_day_ids'] = []

        config = request.env['rental.online.appointment.config'].sudo().get_config()
        if not self._is_valid_selected_time(config, flow):
            return {
                'ok': False,
                'error': _('Selected time is no longer available. Please choose another slot.'),
            }

        _set_flow(flow)
        next_url = '/online-appointment/details' if config.use_location_based_schedule else '/online-appointment/cleaners'

        return {'ok': True, 'next_url': next_url}

    # ------------------------------------------------------------
    # Step 2 - Cleaners
    # ------------------------------------------------------------

    @http.route(['/online-appointment/cleaners'], type='http', auth='public', website=True, methods=['GET'])
    def online_appointment_cleaners(self, country_id=None, **get):
        env = request.env
        flow = _get_flow()

        config = env['rental.online.appointment.config'].sudo().get_config()

        if config.use_location_based_schedule and not (flow.get('street') or flow.get('city_area_id')):
            return request.redirect('/online-appointment/details')

        if not flow.get('date') or not flow.get('selected_time'):
            return request.redirect('/online-appointment')

        company = env.company
        Employee = env['hr.employee'].sudo()

        try:
            country_id = int(country_id or get.get('country_id') or 0)
        except Exception:
            country_id = 0

        all_cleaners = Employee.search([
            ('company_id', '=', company.id),
            ('is_cleaner', '=', True),
            ('active', '=', True),
        ])
        all_country_ids = all_cleaners.mapped('country_id').ids
        Country = env['res.country'].sudo()
        nationality_options = Country.search([('id', 'in', all_country_ids)], order='name')

        preferred_schedule = []
        preferred_schedule_label = None

        ScheduleMap = env['rental.schedule.city.map'].sudo()
        CityArea = env['rental.city.area'].sudo()
        user = request.env.user
        mapping = False

        if config.use_location_based_schedule:
            base_domain = [('company_id', 'in', [False, company.id])]

            city_area_id = flow.get('city_area_id')
            if city_area_id:
                area = CityArea.browse(city_area_id)
                if area and area.exists():
                    area_ids = CityArea.search([
                        ('name', '=ilike', area.name),
                        ('company_id', 'in', [False, company.id]),
                    ])
                    mapping = ScheduleMap.search(
                        base_domain + [('city_ids', 'in', area_ids.ids)],
                        order='sequence',
                    )

            if not mapping and not user._is_public():
                partner = user.partner_id.sudo()
                city_rec = False

                if partner.city:
                    city_rec = CityArea.search(
                        [
                            ('name', 'ilike', partner.city),
                            ('company_id', 'in', [False, company.id]),
                        ],
                        order='id',
                        limit=1,
                    )

                if city_rec:
                    city_ids = CityArea.search([
                        ('name', '=ilike', city_rec.name),
                        ('company_id', 'in', [False, company.id]),
                    ])
                    mapping = ScheduleMap.search(
                        base_domain + [('city_ids', 'in', city_ids.ids)],
                        order='sequence',
                    )

                if not mapping and partner.state_id:
                    mapping = ScheduleMap.search(
                        base_domain + [('state_id', '=', partner.state_id.id)],
                        order='sequence',
                        limit=1,
                    )

            if mapping:
                preferred_schedule = list(set(mapping.mapped('schedule')))

        # Accommodation rule: an area can map to more than one accommodation
        # (schedule). Cleaners from different accommodations must never be mixed
        # on a single booking, so when several apply we surface only ONE -- the
        # least-busy accommodation (fewest upcoming appointments).
        if preferred_schedule and len(preferred_schedule) > 1:
            preferred_schedule = [self._least_busy_schedule(preferred_schedule, company)]

        domain = [
            ('company_id', '=', company.id),
            ('is_cleaner', '=', True),
            ('active', '=', True),
        ]
        if country_id:
            domain.append(('country_id', '=', country_id))
        if preferred_schedule:
            domain.append(('schedule', 'in', preferred_schedule))

        cleaners = Employee.search(domain, order='name')

        ProductTmpl = env['product.template'].sudo()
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

        start_dt, end_dt = self._get_flow_interval(flow)
        if start_dt and end_dt:
            cleaners = self._filter_cleaners_on_leave(cleaners, start_dt, end_dt)
            cleaners = self._filter_cleaners_on_orders(cleaners, start_dt, end_dt)
            cleaners = self._filter_cleaners_on_holds(cleaners, start_dt, end_dt)

        # #6: surface the least-busy cleaners first (fewest orders). Nothing is
        # hidden; only the display order changes.
        cleaners = self._sort_cleaners_least_busy(cleaners)

        schedule_field = Employee._fields.get('schedule')
        schedule_selection = dict(schedule_field.selection) if schedule_field and schedule_field.selection else {}
        if preferred_schedule:
            if len(preferred_schedule) == 1:
                preferred_schedule_label = schedule_selection.get(preferred_schedule[0])
            else:
                preferred_schedule_label = ", ".join(
                    schedule_selection.get(s) or s for s in preferred_schedule
                )

        country_flags = {}
        for c in nationality_options:
            country_flags[c.id] = self._country_flag_emoji(c.code or '')

        raw_time = flow.get('selected_time')
        time_str_12 = False
        if raw_time:
            try:
                hh, mm = map(int, raw_time.split(':')[:2])
                suffix = _('AM') if hh < 12 else _('PM')
                hh12 = hh % 12 or 12
                time_str_12 = f"{hh12:02d}:{mm:02d} {suffix}"
            except Exception:
                time_str_12 = raw_time

        values = {
            'flow': flow,
            'cleaners': cleaners,
            'nationality_options': nationality_options,
            'selected_country_id': country_id,
            'schedule_labels': schedule_selection,
            'preferred_schedule': preferred_schedule,
            'preferred_schedule_label': preferred_schedule_label,
            'country_flags': country_flags,
            'date_str': flow.get('date'),
            'time_str': time_str_12,
            'raw_time_str': raw_time,
            'duration_hours': flow.get('duration_hours'),
            'config': config,
        }
        return request.render('swar_online_appointment.online_appointment_cleaners', values)

    @http.route('/online-appointment/step2/save', type='json', auth='public', website=True)
    def online_appointment_step2_save(self, cleaner_ids=None, **payload):
        """
        Persist chosen cleaners into the session.
        """
        flow = _get_flow()
        cleaner_ids = cleaner_ids or payload.get('cleaner_ids') or []
        if isinstance(cleaner_ids, str):
            cleaner_ids = [cleaner_ids]
        try:
            cleaner_ids = [int(x) for x in cleaner_ids]
        except Exception:
            cleaner_ids = []

        flow['cleaner_ids'] = cleaner_ids

        config = request.env['rental.online.appointment.config'].sudo().get_config()
        if not self._is_valid_selected_time(config, flow):
            return {
                'ok': False,
                'error': _('Selected time is no longer available. Please choose another slot.'),
            }

        env = request.env
        cleaners = env['hr.employee'].sudo().browse(cleaner_ids)

        # Accommodation rule: all selected cleaners must belong to the SAME
        # accommodation (schedule). A cleaner with no accommodation set counts as
        # its own group, so it can only pair with other unassigned cleaners.
        # This is the safety net behind the single-accommodation cleaners page.
        if len(cleaners) > 1 and len(set(cleaners.mapped('schedule'))) > 1:
            return {
                'ok': False,
                'error': _('Please select cleaners from the same accommodation only.'),
            }

        start_dt, end_dt = self._get_flow_interval(flow)
        if not start_dt or not end_dt:
            return {
                'ok': False,
                'error': _('Selected time is no longer available. Please choose another slot.'),
            }

        available = cleaners
        available = self._filter_cleaners_on_leave(available, start_dt, end_dt)
        available = self._filter_cleaners_on_orders(available, start_dt, end_dt)
        available = self._filter_cleaners_on_holds(available, start_dt, end_dt)

        unavailable = cleaners - available
        if unavailable:
            names = ", ".join(unavailable.mapped('name'))
            return {
                'ok': False,
                'error': _("These cleaners are no longer available: %s. Please choose another cleaner.") % names,
                'unavailable_ids': unavailable.ids,
            }

        _set_flow(flow)

        config = request.env['rental.online.appointment.config'].sudo().get_config()
        if config.use_location_based_schedule:
            next_url = '/online-appointment/review'
        else:
            next_url = '/online-appointment/details'

        return {'ok': True, 'next_url': next_url}

    # ------------------------------------------------------------
    # STEP 3 ? DETAILS & ADDRESS
    # ------------------------------------------------------------
    @http.route(['/online-appointment/details'], type='http', auth='public', website=True, methods=['GET'])
    def online_appointment_details(self, **get):
        env = request.env
        flow = _get_flow()

        if not flow.get('date') or not flow.get('selected_time'):
            return request.redirect('/online-appointment')

        config = env['rental.online.appointment.config'].sudo().get_config()

        if not config.use_location_based_schedule and not flow.get('cleaner_ids'):
            return request.redirect('/online-appointment/cleaners')

        company = env.company

        user = env.user
        partner = user.partner_id.sudo() if not user._is_public() else None

        CityArea = env['rental.city.area'].sudo()
        areas = CityArea.search([('company_id', 'in', [False, company.id])], order='name')
        unique_ids = []
        seen = set()
        for area in areas:
            key = (area.name or '').strip().lower()
            if key in seen:
                continue
            seen.add(key)
            unique_ids.append(area.id)
        areas = CityArea.browse(unique_ids)

        addresses = env['res.partner'].sudo().browse()
        default_shipping_id = False
        partner_shipping_id = flow.get('partner_shipping_id')

        if partner:
            addresses = partner.child_ids.filtered(
                lambda a: a.type in ('delivery', 'other') and (not a.company_id or a.company_id == company)
            )
            if partner_shipping_id:
                default_shipping_id = partner_shipping_id
            else:
                addr_id = partner.address_get(['delivery']).get('delivery')
                default_shipping_id = addr_id or partner.id

        def _default(val_key, partner_attr=None):
            if flow.get(val_key):
                return flow.get(val_key)
            if partner and partner_attr:
                return getattr(partner, partner_attr, '') or ''
            return ''

        defaults = {
            'contact_name': _default('contact_name', 'name'),
            'phone': _default('phone', 'phone'),
            'whatsapp': _default('whatsapp', 'mobile'),
            'street': _default('street', 'street'),
            'building': _default('building'),
            'block': _default('zip', 'zip'),
            'notes': _default('notes'),
            'map_location': _default('map_location', 'map_location'),
        }

        city_area_id = flow.get('city_area_id')
        if not city_area_id and partner and partner.city:
            city_match = CityArea.search([
                ('name', 'ilike', partner.city),
                ('company_id', 'in', [False, company.id]),
            ], limit=1)
            if city_match:
                city_area_id = city_match.id

        if city_area_id and city_area_id not in areas.ids:
            areas |= CityArea.browse(city_area_id)

        tool_product = config.tool_product_id
        delivery_product = config.delivery_product_id
        currency = company.currency_id or env.company.currency_id

        tool_price_per_hour = tool_product.lst_price if tool_product else 0.0
        delivery_amount = delivery_product.lst_price if delivery_product else 0.0

        start_dt, end_dt = self._get_flow_interval(flow)
        start_label = start_dt.strftime('%I:%M %p') if start_dt else ''
        end_label = end_dt.strftime('%I:%M %p') if end_dt else ''

        cleaners = env['hr.employee'].sudo().browse(flow.get('cleaner_ids') or [])

        values = {
            'flow': flow,
            'config': config,
            'partner': partner,
            'addresses': addresses,
            'default_shipping_id': default_shipping_id,
            'partner_shipping_id': partner_shipping_id,
            'areas': areas,
            'defaults': defaults,
            'city_area_id': city_area_id,
            'cleaners': cleaners,
            'tool_price_per_hour': tool_price_per_hour,
            'delivery_amount': delivery_amount,
            'currency': currency,
            'start_label': start_label,
            'end_label': end_label,
        }
        return request.render('swar_online_appointment.online_appointment_details', values)

    @http.route('/online-appointment/step3/save', type='json', auth='public', website=True)
    def online_appointment_step3_save(self, **payload):
        flow = _get_flow()
        if not flow.get('date') or not flow.get('selected_time'):
            return {'ok': False, 'redirect': '/online-appointment'}

        for key in ['contact_name', 'phone', 'whatsapp', 'street', 'building', 'notes', 'map_location']:
            flow[key] = payload.get(key) or ''

        flow['zip'] = payload.get('block') or payload.get('zip') or ''
        flow['block'] = flow['zip']

        city_area_id = payload.get('city_area_id')
        try:
            flow['city_area_id'] = int(city_area_id) if city_area_id else False
        except Exception:
            flow['city_area_id'] = False

        raw_is_tool = payload.get('is_tool')
        flow['is_tool'] = str(raw_is_tool).lower() in ('1', 'true', 'on', 'yes')

        partner_shipping_id = payload.get('partner_shipping_id')
        if partner_shipping_id and partner_shipping_id not in (False, 'false', '0', 'null', 'None', 'none', ''):
            if partner_shipping_id != 'new':
                try:
                    flow['partner_shipping_id'] = int(partner_shipping_id)
                except Exception:
                    flow['partner_shipping_id'] = False
            else:
                flow['partner_shipping_id'] = False
        else:
            flow['partner_shipping_id'] = False

        _set_flow(flow)

        config = request.env['rental.online.appointment.config'].sudo().get_config()
        if config.use_location_based_schedule:
            next_url = '/online-appointment/cleaners'
        else:
            next_url = '/online-appointment/review'

        return {'ok': True, 'next_url': next_url}

    # ------------------------------------------------------------
    # STEP 4 ? REVIEW (still placeholder for final confirmation)
    # ------------------------------------------------------------
    @http.route(['/online-appointment/review'], type='http', auth='public', website=True, methods=['GET'])
    def online_appointment_review(self, **get):
        env = request.env
        flow = _get_flow()

        if not flow.get('date') or not flow.get('selected_time'):
            return request.redirect('/online-appointment')

        config = env['rental.online.appointment.config'].sudo().get_config()
        company = env.company
        currency = company.currency_id or env.company.currency_id

        user = env.user
        partner = user.partner_id.sudo() if not user._is_public() else None

        cleaners = env['hr.employee'].sudo().browse(flow.get('cleaner_ids') or [])

        CityArea = env['rental.city.area'].sudo()
        area = CityArea.browse(flow.get('city_area_id')) if flow.get('city_area_id') else CityArea.browse()

        start_local, end_local = self._get_flow_interval(flow)
        if not start_local or not end_local:
            return request.redirect('/online-appointment')

        start_label = start_local.strftime('%I:%M %p') if start_local else ''
        end_label = end_local.strftime('%I:%M %p') if end_local else ''

        duration_hours = int(flow.get('duration_hours') or 1)

        start_dt_utc, end_dt_utc = self._compute_slot_interval_from_flow(env, flow)
        if not start_dt_utc or not end_dt_utc:
            return request.redirect('/online-appointment')

        Hold = env['online.appointment.slot.hold'].sudo()
        Hold.hold_slot_for_cleaners(flow, cleaners, start_dt_utc, end_dt_utc)

        ProductTmpl = env['product.template'].sudo()
        Product = env['product.product'].sudo()

        def _compute_line_detail(product, qty):
            price_unit = product.lst_price if product else 0.0
            if not product or not qty:
                return {
                    'product': product,
                    'qty': qty or 0.0,
                    'price_unit': price_unit,
                    'subtotal_excl': 0.0,
                    'vat': 0.0,
                    'total_incl': 0.0,
                }
            if config and config.online_tax_id:
                taxes = config.online_tax_id
            else:
                taxes = product.taxes_id.filtered(lambda t: not t.company_id or t.company_id.id == company.id)
            res = taxes.compute_all(
                price_unit,
                currency,
                qty,
                product=product,
                partner=partner,
            )
            subtotal_excl = res['total_excluded']
            total_incl = res['total_included']
            return {
                'product': product,
                'qty': qty,
                'price_unit': price_unit,
                'subtotal_excl': subtotal_excl,
                'vat': total_incl - subtotal_excl,
                'total_incl': total_incl,
            }

        cleaner_lines = []
        service_excl = service_vat = service_incl = 0.0

        for cleaner in cleaners:
            tmpl = ProductTmpl.search([('employee_id', '=', cleaner.id)], limit=1)
            if not tmpl:
                continue
            prod = Product.search([('product_tmpl_id', '=', tmpl.id)], limit=1)
            if not prod:
                continue

            line_vals = _compute_line_detail(prod, duration_hours)
            line_vals['cleaner'] = cleaner
            cleaner_lines.append(line_vals)

            service_excl += line_vals['subtotal_excl']
            service_vat += line_vals['vat']
            service_incl += line_vals['total_incl']

        is_tool = bool(flow.get('is_tool'))
        tools_line = None
        if is_tool and config.tool_product_id:
            tools_line = _compute_line_detail(config.tool_product_id, duration_hours)

        delivery_line = None
        if config.delivery_product_id:
            delivery_line = _compute_line_detail(config.delivery_product_id, 1.0)

        total_excl = service_excl
        total_vat = service_vat
        total_incl = service_incl

        if tools_line:
            total_excl += tools_line['subtotal_excl']
            total_vat += tools_line['vat']
            total_incl += tools_line['total_incl']

        if delivery_line:
            total_excl += delivery_line['subtotal_excl']
            total_vat += delivery_line['vat']
            total_incl += delivery_line['total_incl']

        recurrence_info = {
            'is_recurring': False,
            'summary': '',
            'occurrences': [],
            'total_visits': 0,
            'has_no_end': False,
        }
        recurrence_summary = ''

        values = {
            'flow': flow,
            'cleaners': cleaners,
            'area': area if area and area.exists() else False,
            'start_label': start_label,
            'end_label': end_label,
            'duration_hours': duration_hours,
            'currency': currency,

            'back_url': '/online-appointment/cleaners' if config and config.use_location_based_schedule else '/online-appointment/details',

            'cleaner_lines': cleaner_lines,
            'tools_line': tools_line,
            'delivery_line': delivery_line,

            'total_excl': total_excl,
            'total_vat': total_vat,
            'total_incl': total_incl,

            'is_recurring': False,
            'recurrence_info': recurrence_info,
            'recurrence_summary': recurrence_summary,
        }
        return request.render('swar_online_appointment.online_appointment_review_placeholder', values)

    # ------------------------------------------------------------
    # FINAL CONFIRM ? CREATE ORDER
    # ------------------------------------------------------------
    @http.route('/online-appointment/confirm-booking', type='http', auth='public', website=True, methods=['POST'])
    def online_appointment_confirm_booking(self, **post):
        env = request.env
        flow = _get_flow()

        if not flow.get('date') or not flow.get('selected_time'):
            return request.redirect('/online-appointment')

        if not flow.get('cleaner_ids'):
            return request.redirect('/online-appointment/cleaners')

        if not flow.get('contact_name') or not (flow.get('phone') or flow.get('whatsapp')):
            return request.redirect('/online-appointment/details')

        company = env.company
        Partner = env['res.partner'].sudo()
        Employee = env['hr.employee'].sudo()
        ProductTmpl = env['product.template'].sudo()
        Product = env['product.product'].sudo()
        SaleOrder = env['sale.order'].sudo()
        SaleOrderLine = env['sale.order.line'].sudo()

        # Config (for tools / delivery products)
        Config = env['rental.online.appointment.config'].sudo()
        config = Config.get_config()

        if not self._is_valid_selected_time(config, flow):
            return request.redirect('/online-appointment')

        start_dt_local, end_dt_local = self._get_flow_interval(flow)
        if not start_dt_local or not end_dt_local:
            return request.redirect('/online-appointment')

        cleaners = env['hr.employee'].sudo().browse(flow.get('cleaner_ids') or [])
        available = cleaners
        available = self._filter_cleaners_on_leave(available, start_dt_local, end_dt_local)
        available = self._filter_cleaners_on_orders(available, start_dt_local, end_dt_local)
        available = self._filter_cleaners_on_holds(available, start_dt_local, end_dt_local)

        if cleaners - available:
            return request.redirect('/online-appointment/cleaners')

        # 2) Partner (customer)
        user = env.user
        partner = user.partner_id.sudo() if not user._is_public() else None

        contact_name = (flow.get('contact_name') or '').strip() or "Online Customer"
        phone = (flow.get('phone') or '').strip() or False
        whatsapp = (flow.get('whatsapp') or '').strip() or False

        street = flow.get('street') or False
        building = flow.get('building') or False
        block = flow.get('block') or False
        notes = (flow.get('notes') or '').strip() or False
        map_location = flow.get('map_location') or False
        city_area_id = flow.get('city_area_id')

        Partner = env['res.partner'].sudo()
        CityArea = env['rental.city.area'].sudo()

        # Resolve area ? city name (string for res.partner.city)
        area_city_name = False
        if city_area_id:
            area = CityArea.browse(city_area_id)
            if area and area.exists():
                area_city_name = area.name

        # --- create / update MAIN partner ---
        if not partner:
            partner_vals = {
                'name': contact_name,
                'phone': phone,
                'mobile': whatsapp,
                'street': street,
                'company_id': company.id,
            }
            if 'building' in Partner._fields:
                partner_vals['building'] = building
            if 'zip' in Partner._fields:
                partner_vals['zip'] = block
            if 'map_location' in Partner._fields:
                partner_vals['map_location'] = map_location
            if area_city_name and 'city' in Partner._fields:
                partner_vals['city'] = area_city_name

            partner = Partner.create(partner_vals)
        else:
            vals_update = {}
            if phone and partner.phone != phone:
                vals_update['phone'] = phone
            if whatsapp and partner.mobile != whatsapp:
                vals_update['mobile'] = whatsapp
            if street and partner.street != street:
                vals_update['street'] = street
            if 'building' in Partner._fields and partner.building != building:
                vals_update['building'] = building
            if 'zip' in Partner._fields and partner.zip != block:
                vals_update['zip'] = block
            if 'map_location' in Partner._fields and partner.map_location != map_location:
                vals_update['map_location'] = map_location
            # if area_city_name and 'city' in Partner._fields and partner.city != area_city_name:
            #     vals_update['city'] = area_city_name

            if vals_update:
                partner.write(vals_update)

        partner_shipping = False
        shipping_id = flow.get('partner_shipping_id')
        if shipping_id:
            partner_shipping = Partner.browse(shipping_id).exists()

        shipping_vals = {
            'name': contact_name,
            'phone': phone,
            'mobile': whatsapp,
            'street': street,
            'company_id': company.id,
        }

        extra_parts = []
        if building:
            extra_parts.append(f"Bldg {building}")
        if block:
            extra_parts.append(f"Block {block}")
        if extra_parts:
            shipping_vals['street2'] = ", ".join(extra_parts)

        if 'building' in Partner._fields:
            shipping_vals['building'] = building
        if 'zip' in Partner._fields:
            shipping_vals['zip'] = block
        if 'map_location' in Partner._fields:
            shipping_vals['map_location'] = map_location
        if area_city_name and 'city' in Partner._fields:
            shipping_vals['city'] = area_city_name

        if partner_shipping:
            if partner_shipping.id == partner.id:
                update_vals = shipping_vals.copy()
                partner.write(update_vals)
                partner_shipping = partner
            else:
                update_vals = shipping_vals.copy()
                # force type to 'delivery':
                # update_vals['type'] = 'delivery'
                partner_shipping.write(update_vals)
        else:
            shipping_vals.update({
                'type': 'delivery',
                'parent_id': partner.id,
            })
            partner_shipping = Partner.create(shipping_vals)

        start_dt, end_dt = self._compute_slot_interval_from_flow(env, flow)
        if not start_dt or not end_dt:
            return request.redirect('/online-appointment')

        raw_duration = int(flow.get('duration_hours') or 1)
        if end_dt <= start_dt:
            end_dt = start_dt + relativedelta(hours=max(raw_duration, 1))

        start_dt_str = fields.Datetime.to_string(start_dt)
        end_dt_str = fields.Datetime.to_string(end_dt)

        delta_seconds = (end_dt - start_dt).total_seconds()
        duration_hours = int(delta_seconds // 3600) or max(raw_duration, 1)

        _logger.info(
            "ONLINE APPT SLOT (NO WIZARD): start_dt=%s end_dt=%s duration_hours=%s flow=%s",
            start_dt_str, end_dt_str, duration_hours, flow
        )

        cleaners = Employee.browse(flow.get('cleaner_ids') or [])
        product_ids = []
        for cleaner in cleaners:
            tmpl = ProductTmpl.search([('employee_id', '=', cleaner.id)], limit=1)
            if not tmpl:
                continue
            prod = Product.search([('product_tmpl_id', '=', tmpl.id)], limit=1)
            if not prod:
                continue
            product_ids.append(prod.id)

        if not product_ids:
            _logger.warning(
                "Online appointment: no products found for cleaners %s (flow=%s)",
                cleaners.ids, flow,
            )
            raise UserError(_("We could not find products for the selected cleaners. Please contact us."))

        schedule = cleaners[:1].schedule if cleaners else False

        driver = False
        if schedule and 'is_driver' in Employee._fields and 'schedule' in Employee._fields:
            driver_candidates = Employee.search([
                ('is_driver', '=', True),
                ('schedule', '=', schedule),
            ])
            if driver_candidates:
                domain = [('driver_id', 'in', driver_candidates.ids)]
                if 'is_rental_order' in SaleOrder._fields:
                    domain.append(('is_rental_order', '=', True))
                order_counts = SaleOrder.read_group(domain, ['driver_id'], ['driver_id'])
                count_map = {
                    rec['driver_id'][0]: rec['driver_id_count']
                    for rec in order_counts if rec.get('driver_id')
                }

                best_driver = None
                best_count = None
                for d in driver_candidates:
                    c = count_map.get(d.id, 0)
                    if best_count is None or c < best_count:
                        best_driver = d
                        best_count = c
                driver = best_driver

        if not driver and schedule and 'schedule' in Employee._fields:
            driver = Employee.search([('schedule', '=', schedule)], limit=1)

        driver_id = driver.id if driver else False

        visit_type = flow.get('visit_type') or 'single'
        repeat = (visit_type == 'recurring')

        def _to_int(val, default=0):
            try:
                return int(val)
            except Exception:
                return default

        repeat_interval = _to_int(flow.get('repeat_interval') or 1, 1)
        repeat_number = _to_int(flow.get('repeat_number') or 0, 0)
        repeat_unit = (flow.get('repeat_unit') or 'week').strip()
        repeat_type = (flow.get('repeat_type') or 'forever').strip()
        repeat_until = flow.get('repeat_until') or False
        repeat_interval_day_ids = flow.get('repeat_interval_day_ids') or []

        order_vals = {
            'partner_id': partner.id,
            'partner_invoice_id': partner.id,
            'partner_shipping_id': partner_shipping.id,
            'company_id': company.id,
            'date_order': fields.Datetime.now(),
            'note': (flow.get('notes') or '').strip() or False,
        }

        if 'rental_start_date' in SaleOrder._fields:
            order_vals['rental_start_date'] = start_dt_str
        if 'rental_return_date' in SaleOrder._fields:
            order_vals['rental_return_date'] = end_dt_str
        if 'rental_end_date' in SaleOrder._fields:
            order_vals['rental_end_date'] = end_dt_str

        if 'duration' in SaleOrder._fields:
            order_vals['duration'] = duration_hours
        if 'duration_hours' in SaleOrder._fields:
            order_vals['duration_hours'] = duration_hours
        if 'rental_duration' in SaleOrder._fields:
            order_vals['rental_duration'] = duration_hours

        if 'schedule' in SaleOrder._fields and schedule:
            order_vals['schedule'] = schedule
        if 'driver_id' in SaleOrder._fields and driver_id:
            order_vals['driver_id'] = driver_id
        if 'is_tool' in SaleOrder._fields:
            order_vals['is_tool'] = bool(flow.get('is_tool'))
        elif 'is_rental_order' in SaleOrder._fields:
            order_vals['is_rental_order'] = True

        if repeat:
            if 'repeat' in SaleOrder._fields:
                order_vals['repeat'] = True
            if 'repeat_unit' in SaleOrder._fields:
                order_vals['repeat_unit'] = repeat_unit
            if 'repeat_interval' in SaleOrder._fields:
                order_vals['repeat_interval'] = repeat_interval
            if 'repeat_type' in SaleOrder._fields:
                order_vals['repeat_type'] = repeat_type
            if 'repeat_until' in SaleOrder._fields:
                order_vals['repeat_until'] = repeat_until or False
            if 'repeat_number' in SaleOrder._fields:
                order_vals['repeat_number'] = repeat_number

        order = SaleOrder.create(order_vals)

        for product in Product.browse(product_ids):
            line_vals = {
                'order_id': order.id,
                'product_id': product.id,
                'name': (
                    product.get_product_multiline_description_sale()
                    if hasattr(product, 'get_product_multiline_description_sale')
                    else product.name
                ),
                'product_uom_qty': duration_hours,
            }
            if 'is_rental' in SaleOrderLine._fields:
                line_vals['is_rental'] = True
            if 'rental_start_date' in SaleOrderLine._fields:
                line_vals['rental_start_date'] = start_dt_str
            if 'rental_return_date' in SaleOrderLine._fields:
                line_vals['rental_return_date'] = end_dt_str
            if 'rental_end_date' in SaleOrderLine._fields:
                line_vals['rental_end_date'] = end_dt_str

            SaleOrderLine.create(line_vals)

        is_tool = bool(flow.get('is_tool'))

        if config and config.delivery_product_id:
            delivery_product = config.delivery_product_id
            SaleOrderLine.create({
                'order_id': order.id,
                'product_id': delivery_product.id,
                'name': (
                    delivery_product.get_product_multiline_description_sale()
                    if hasattr(delivery_product, 'get_product_multiline_description_sale')
                    else delivery_product.name
                ),
                'product_uom_qty': 1.0,
            })

        if is_tool and config and config.tool_product_id:
            tool_product = config.tool_product_id
            if 'is_tool' in order._fields and not order.is_tool:
                order.is_tool = True

            SaleOrderLine.create({
                'order_id': order.id,
                'product_id': tool_product.id,
                'name': (
                    tool_product.get_product_multiline_description_sale()
                    if hasattr(tool_product, 'get_product_multiline_description_sale')
                    else tool_product.name
                ),
                'product_uom_qty': duration_hours,
            })

        # Override the tax on every online order line with the tax configured on
        # the online appointment config, if any. The configured tax is expected
        # to be price-EXCLUDED, so each product's catalog price (lst_price) is
        # treated as the net base and the tax is added on top. This also keeps
        # order.amount_total correct for the payment step below. Leaving the
        # config tax empty keeps each product's own (default) tax.
        if config and config.online_tax_id:
            order.order_line.write({'tax_id': [(6, 0, config.online_tax_id.ids)]})

        if 'is_rental_order' in order._fields and not order.is_rental_order:
            order.is_rental_order = True

        session_id = request.session.sid
        order.online_appointment_session_id = session_id

        self._notify_admin_online_new_order(order)

        config = request.env['rental.online.appointment.config'].sudo().get_config()
        payment_mode = config.payment_mode or 'none'
        partial_percent = config.payment_partial_percent or 0.0
        deadline_minutes = config.payment_deadline_minutes or 0

        values_to_write = {
            'online_appointment_payment_required': False,
            'online_appointment_payment_state': 'no_payment',
            'online_appointment_payment_deadline': False,
        }

        if payment_mode in ('full', 'partial'):
            amount_to_pay = order.amount_total
            if payment_mode == 'partial' and partial_percent:
                amount_to_pay = order.amount_total * (partial_percent / 100.0)

            payment_deadline = False
            if deadline_minutes:
                payment_deadline = fields.Datetime.now() + relativedelta(minutes=deadline_minutes)

            values_to_write.update({
                'online_appointment_payment_required': True,
                'online_appointment_payment_state': 'pending',
                'online_appointment_payment_deadline': payment_deadline,
            })

            order.write(values_to_write)

            PaymentLinkWizard = request.env['payment.link.wizard'].sudo().with_context(
                active_model='sale.order',
                active_id=order.id,
            )
            wizard = PaymentLinkWizard.create({
                'amount': amount_to_pay,
                'currency_id': order.currency_id.id,
            })
            payment_link = wizard.link

            request.session.pop(SESSION_KEY, None)
            request.session.modified = True

            return request.redirect(payment_link)

        Hold = request.env['online.appointment.slot.hold'].sudo()
        Hold.consume_for_session(session_id, order)

        request.session.pop(SESSION_KEY, None)
        request.session.modified = True

        return request.redirect('/online-appointment/thank-you?order=%s' % order.id)

    # ------------------------------------------------------------
    # THANK YOU PAGE
    # ------------------------------------------------------------
    @http.route(['/online-appointment/thank-you'], type='http', auth='public', website=True)
    def online_appointment_thank_you(self, order=None, **kw):
        SaleOrder = request.env['sale.order'].sudo()
        Config = request.env['rental.online.appointment.config'].sudo()

        order_rec = False
        if order:
            try:
                order_rec = SaleOrder.browse(int(order)).exists()
            except Exception:
                order_rec = False

        website = getattr(request, 'website', False)
        company = website.company_id if website else request.env.company

        config_rec = Config.search([('company_id', '=', company.id)], limit=1)
        flex_minutes = config_rec.arrival_flexibility_minutes if config_rec and config_rec.arrival_flexibility_minutes else 30

        cleaner = False
        date_time = False
        area = False

        if order_rec:
            fields_map = order_rec._fields

            if 'appointment_cleaner_id' in fields_map:
                cleaner = order_rec.appointment_cleaner_id
            elif 'cleaner_id' in fields_map:
                cleaner = order_rec.cleaner_id

            if 'appointment_datetime' in fields_map:
                date_time = order_rec.appointment_datetime
            elif 'appointment_date' in fields_map:
                date_time = order_rec.appointment_date

            if 'appointment_area_id' in fields_map:
                area = order_rec.appointment_area_id
            elif 'area_id' in fields_map:
                area = order_rec.area_id

        values = {
            'order': order_rec,
            'total_amount': order_rec.amount_total if order_rec else 0.0,
            'cleaner': cleaner,
            'date_time': date_time,
            'area': area,
            'flex_minutes': flex_minutes,
        }
        return request.render('swar_online_appointment.online_appointment_thank_you', values)

    def _compute_slots_for_day(self, config, selected_date, duration_hours, day_part):
        env = request.env

        # Friday (weekday index 4) is a public holiday ? no slots
        if selected_date.weekday() == 4:
            return []

        effective = self._get_effective_hours(config, selected_date)

        if day_part == 'pm':
            start_hour = effective['evening_start']
            window_end_hour = effective['evening_end']
        else:
            start_hour = effective['morning_start']
            window_end_hour = effective['morning_end']

        hard_end_hour = window_end_hour

        slots = []

        shift_start = datetime.combine(selected_date, float_to_time(start_hour))
        window_end = datetime.combine(selected_date, float_to_time(window_end_hour))
        hard_end = datetime.combine(selected_date, float_to_time(hard_end_hour))

        if window_end <= shift_start or hard_end <= shift_start:
            return slots

        try:
            step_minutes = int(config.slot_interval_minutes or 15)
        except Exception:
            step_minutes = 15
        if step_minutes <= 0:
            step_minutes = 15

        step = timedelta(minutes=step_minutes)
        duration_td = timedelta(hours=float(duration_hours or 0.0))

        min_hours = float(config.min_hours_before_slot or 0.0)
        min_start_dt = None
        if min_hours > 0:
            tz_name = env.context.get('tz') or env.user.tz or 'Asia/Bahrain'
            try:
                tz = pytz.timezone(tz_name)
            except Exception:
                tz = pytz.timezone('Asia/Bahrain')

            now_utc = fields.Datetime.now()
            now_utc = pytz.UTC.localize(now_utc)
            now_local = now_utc.astimezone(tz).replace(tzinfo=None)

            today = fields.Date.context_today(env.user)
            if selected_date == today:
                min_start_dt = now_local + timedelta(hours=min_hours)

        current = shift_start
        while current < window_end:
            if (not min_start_dt or current >= min_start_dt):
                if current + duration_td <= window_end:
                    slots.append({
                        'label': current.strftime('%I:%M %p'),
                        'value': current.strftime('%H:%M'),
                    })

            current += step

        return slots

    def _get_flow_interval(self, flow):
        date_str = flow.get('date')
        time_str = flow.get('selected_time')
        duration_hours = int(flow.get('duration_hours') or 1)

        if not date_str or not time_str:
            return None, None

        try:
            start_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        except Exception:
            return None, None

        end_dt = start_dt + timedelta(hours=duration_hours)
        return start_dt, end_dt

    def _filter_cleaners_on_leave(self, cleaners, start_dt, end_dt):
        if not cleaners:
            return cleaners

        env = request.env
        Leave = env['hr.leave'].sudo()
        CalendarLeave = env['resource.calendar.leaves'].sudo()

        date_only = start_dt.date()
        company = env.company

        leaves = Leave.search([
            ('employee_id', 'in', cleaners.ids),
            ('state', '=', 'validate'),
            ('request_date_from', '<=', date_only),
            ('request_date_to', '>=', date_only),
        ])
        busy_emp_ids = set(leaves.mapped('employee_id').ids)

        start_day = datetime.combine(date_only, time.min)
        end_day = datetime.combine(date_only, time.max)

        start_day_str = fields.Datetime.to_string(start_day)
        end_day_str = fields.Datetime.to_string(end_day)

        global_leaves = CalendarLeave.search([
            ('time_type', '=', 'leave'),
            ('company_id', 'in', [company.id, False]),
            ('resource_id', '=', False),
            ('date_from', '<=', end_day_str),
            ('date_to', '>=', start_day_str),
        ])

        if global_leaves:
            return cleaners.browse([])

        resource_ids = cleaners.mapped('resource_id').ids
        if resource_ids:
            indiv_leaves = CalendarLeave.search([
                ('time_type', '=', 'leave'),
                ('resource_id', 'in', resource_ids),
                ('date_from', '<=', end_day_str),
                ('date_to', '>=', start_day_str),
            ])
            busy_resource_ids = set(indiv_leaves.mapped('resource_id').ids)

            for emp in cleaners:
                if emp.resource_id.id in busy_resource_ids:
                    busy_emp_ids.add(emp.id)

        return cleaners.filtered(lambda e: e.id not in busy_emp_ids)

    def _sort_cleaners_least_busy(self, cleaners):
        """Order cleaners so the least-busy ones (fewest orders) come first.

        Workload is counted per individual cleaner as the number of upcoming
        (future-dated, non-cancelled) sale order lines that reference the
        cleaner's product. Ties are broken by name so the order stays stable.
        """
        if not cleaners or len(cleaners) < 2:
            return cleaners

        env = request.env
        ProductTmpl = env['product.template'].sudo()
        Product = env['product.product'].sudo()
        SaleOrderLine = env['sale.order.line'].sudo()

        tmpls = ProductTmpl.search([('employee_id', 'in', cleaners.ids)])
        tmpl_to_emp = {t.id: t.employee_id.id for t in tmpls}
        products = Product.search([('product_tmpl_id', 'in', tmpls.ids)])
        prod_to_emp = {
            p.id: tmpl_to_emp.get(p.product_tmpl_id.id)
            for p in products
        }

        load = {c.id: 0 for c in cleaners}
        if prod_to_emp:
            groups = SaleOrderLine.read_group(
                [
                    ('product_id', 'in', list(prod_to_emp.keys())),
                    ('order_id.state', '!=', 'cancel'),
                    ('order_id.rental_start_date', '>=', fields.Datetime.now()),
                ],
                ['product_id'],
                ['product_id'],
            )
            for g in groups:
                pid = g['product_id'] and g['product_id'][0]
                emp_id = prod_to_emp.get(pid)
                if emp_id in load:
                    load[emp_id] += g['product_id_count']

        return cleaners.sorted(key=lambda c: (load.get(c.id, 0), c.name or ''))

    def _least_busy_schedule(self, schedules, company):
        """Return the single least-busy accommodation (schedule) from a list.

        An area can map to more than one accommodation (schedule). Cleaners from
        different accommodations must never be mixed on one booking, so when
        several accommodations apply we surface only ONE: the accommodation
        whose bookable cleaners have the fewest upcoming (future, non-cancelled)
        appointments. Ties -- and any data gaps -- fall back to the first
        schedule in the given order so the choice stays deterministic.
        """
        schedules = [s for s in schedules if s]
        if not schedules:
            return False
        if len(schedules) == 1:
            return schedules[0]

        env = request.env
        Employee = env['hr.employee'].sudo()
        ProductTmpl = env['product.template'].sudo()
        Product = env['product.product'].sudo()
        SaleOrderLine = env['sale.order.line'].sudo()

        cleaners = Employee.search([
            ('company_id', '=', company.id),
            ('is_cleaner', '=', True),
            ('active', '=', True),
            ('schedule', 'in', schedules),
        ])
        emp_to_sched = {e.id: e.schedule for e in cleaners}

        tmpls = ProductTmpl.search([('employee_id', 'in', cleaners.ids)])
        tmpl_to_emp = {t.id: t.employee_id.id for t in tmpls}
        products = Product.search([('product_tmpl_id', 'in', tmpls.ids)])
        prod_to_sched = {
            p.id: emp_to_sched.get(tmpl_to_emp.get(p.product_tmpl_id.id))
            for p in products
        }

        load = {s: 0 for s in schedules}
        if prod_to_sched:
            groups = SaleOrderLine.read_group(
                [
                    ('product_id', 'in', list(prod_to_sched.keys())),
                    ('order_id.state', '!=', 'cancel'),
                    ('order_id.rental_start_date', '>=', fields.Datetime.now()),
                ],
                ['product_id'],
                ['product_id'],
            )
            for g in groups:
                pid = g['product_id'] and g['product_id'][0]
                sched = prod_to_sched.get(pid)
                if sched in load:
                    load[sched] += g['product_id_count']

        return min(schedules, key=lambda s: (load.get(s, 0), schedules.index(s)))

    def _filter_cleaners_on_orders(self, cleaners, start_dt, end_dt):

        if not cleaners or not start_dt or not end_dt:
            return cleaners

        env = request.env
        company = env.company

        tz_name = (
                env.context.get('tz')
                or env.user.tz
                or 'Asia/Bahrain'
        )
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Bahrain')

        start_local = start_dt
        end_local = end_dt

        start_utc = tz.localize(start_local).astimezone(pytz.UTC).replace(tzinfo=None)
        end_utc = tz.localize(end_local).astimezone(pytz.UTC).replace(tzinfo=None)

        start_utc_s = fields.Datetime.to_string(start_utc)
        end_utc_s = fields.Datetime.to_string(end_utc)

        ProductTmpl = env['product.template'].sudo()
        Product = env['product.product'].sudo()
        SaleOrder = env['sale.order'].sudo()
        Hold = env['online.appointment.slot.hold'].sudo()

        busy_ids = set()

        current_sid = getattr(request, "session", None) and request.session.sid or False

        for cleaner in cleaners:
            tmpl_ids = ProductTmpl.search([('employee_id', '=', cleaner.id)]).ids
            if not tmpl_ids:
                continue
            product_ids = Product.search([('product_tmpl_id', 'in', tmpl_ids)]).ids
            if not product_ids:
                continue

            order_domain = [
                ('company_id', '=', company.id),
                ('state', 'not in', ['cancel']),
                ('order_line.product_id', 'in', product_ids),
                ('rental_start_date', '<', end_utc_s),
                ('rental_return_date', '>', start_utc_s),
            ]
            orders = SaleOrder.search(order_domain, limit=1)
            if orders:
                busy_ids.add(cleaner.id)
                continue

            hold_domain = [
                ('company_id', '=', company.id),
                ('cleaner_id', '=', cleaner.id),
                ('state', '=', 'on_hold'),
                ('expiry_utc', '>', fields.Datetime.now()),
                ('start_utc', '<', end_utc_s),
                ('end_utc', '>', start_utc_s),
            ]
            if current_sid:
                hold_domain.append(('session_id', '!=', current_sid))

            active_hold = Hold.search(hold_domain, limit=1)
            if active_hold:
                busy_ids.add(cleaner.id)
                continue

        return cleaners.filtered(lambda e: e.id not in busy_ids)

    def _country_flag_emoji(self, code):
        return country_flag_emoji(code)

    def _build_recurrence_preview(self, flow, start_dt, end_dt, max_preview=10):
        visit_type = flow.get('visit_type') or 'single'
        if visit_type != 'recurring' or not start_dt or not end_dt:
            return {
                'is_recurring': False,
                'summary': '',
                'occurrences': [],
                'total_visits': 0,
                'has_no_end': False,
            }

        env = request.env

        duration_hours = int(flow.get('duration_hours') or 1)
        duration_td = timedelta(hours=duration_hours)

        repeat_unit = flow.get('repeat_unit') or 'week'
        repeat_interval = int(flow.get('repeat_interval') or 1)
        repeat_type = flow.get('repeat_type') or 'forever'
        repeat_number = int(flow.get('repeat_number') or 0)
        repeat_until_str = flow.get('repeat_until') or None

        unit_base_map = {
            'day': 'day',
            'week': 'week',
            'month': 'month',
            'year': 'year',
            'day_skip': 'day',
            'week_skip': 'week',
            'month_skip': 'month',
            'year_skip': 'year',
        }
        base_unit = unit_base_map.get(repeat_unit, repeat_unit or 'week')

        end_date_limit = None
        if repeat_type == 'until' and repeat_until_str:
            try:
                end_date_limit = datetime.strptime(repeat_until_str, "%Y-%m-%d").date()
            except Exception:
                end_date_limit = None

        has_no_end = repeat_type == 'forever' and not end_date_limit and not repeat_number

        week_day_labels = []
        python_weekdays = set()
        if repeat_unit == 'week_day':
            week_day_ids = flow.get('repeat_interval_day_ids') or []
            WeekDays = env['week.days'].sudo()
            for day in WeekDays.search([]):
                if day.name:
                    day.name = day.name.capitalize()
            days = WeekDays.browse(week_day_ids)
            for wd in days:
                week_day_labels.append(wd.display_name)
                val = None
                if hasattr(wd, 'weekday'):
                    val = wd.weekday
                elif hasattr(wd, 'dayofweek'):
                    try:
                        val = int(wd.dayofweek)
                    except Exception:
                        val = None
                elif hasattr(wd, 'code'):
                    try:
                        val = int(wd.code)
                    except Exception:
                        val = None
                if isinstance(val, int) and 0 <= val <= 6:
                    python_weekdays.add(val)

        occurrences = []
        total_visits = 0
        max_preview = max_preview or 10
        safety_limit = 500

        if repeat_unit == 'week_day' and python_weekdays:
            current_date = start_dt.date()
            safety = 0

            while True:
                safety += 1
                if safety > safety_limit:
                    break

                if end_date_limit and current_date > end_date_limit:
                    break

                if current_date.weekday() in python_weekdays:
                    total_visits += 1

                    # Add to preview list only if under max_preview
                    if len(occurrences) < max_preview:
                        occ_start = datetime.combine(current_date, start_dt.time())
                        occ_end = occ_start + duration_td
                        label = (
                            f"Visit {total_visits}: "
                            f"{occ_start.strftime('%a %d %b %Y, %I:%M %p')} ? "
                            f"{occ_end.strftime('%I:%M %p')}"
                        )
                        occurrences.append({
                            'index': total_visits,
                            'label': label,
                        })

                    # stop conditions
                    if repeat_type == 'x_times' and repeat_number and total_visits >= repeat_number:
                        break
                    if has_no_end and len(occurrences) >= max_preview:
                        break

                current_date += timedelta(days=1)

        else:
            occ_start = start_dt
            safety = 0

            while True:
                safety += 1
                if safety > safety_limit:
                    break

                if end_date_limit and occ_start.date() > end_date_limit:
                    break

                total_visits += 1
                if len(occurrences) < max_preview:
                    occ_end = occ_start + duration_td
                    label = (
                        f"Visit {total_visits}: "
                        f"{occ_start.strftime('%a %d %b %Y, %I:%M %p')} ? "
                        f"{occ_end.strftime('%I:%M %p')}"
                    )
                    occurrences.append({
                        'index': total_visits,
                        'label': label,
                    })

                if repeat_type == 'x_times' and repeat_number and total_visits >= repeat_number:
                    break
                if has_no_end and len(occurrences) >= max_preview:
                    break

                # Next occurrence
                if base_unit == 'day':
                    occ_start = occ_start + relativedelta(days=repeat_interval)
                elif base_unit == 'week':
                    occ_start = occ_start + relativedelta(weeks=repeat_interval)
                elif base_unit == 'month':
                    occ_start = occ_start + relativedelta(months=repeat_interval)
                elif base_unit == 'year':
                    occ_start = occ_start + relativedelta(years=repeat_interval)
                else:
                    occ_start = occ_start + relativedelta(weeks=repeat_interval)

        if repeat_unit == 'week_day':
            day_label = week_day_labels[0] if week_day_labels else ''
            if repeat_interval == 1:
                summary = f"Every {day_label}" if day_label else "Every week"
            else:
                if day_label:
                    summary = f"Every {repeat_interval} week(s) on {day_label}"
                else:
                    summary = f"Every {repeat_interval} week(s)"
        else:
            if base_unit == 'day':
                unit_label = 'day'
            elif base_unit == 'week':
                unit_label = 'week'
            elif base_unit == 'month':
                unit_label = 'month'
            elif base_unit == 'year':
                unit_label = 'year'
            else:
                unit_label = base_unit or 'week'

            if repeat_interval == 1:
                summary = f"Every {unit_label}"
            else:
                summary = f"Every {repeat_interval} {unit_label}s"

        if repeat_type == 'until' and end_date_limit:
            summary += f" until {end_date_limit.strftime('%d/%m/%Y')}"
        elif repeat_type == 'x_times' and repeat_number:
            summary += f" for {repeat_number} visit(s)"
        elif has_no_end:
            summary += " (no end date)"

        return {
            'is_recurring': True,
            'summary': summary,
            'occurrences': occurrences,
            'total_visits': total_visits,
            'has_no_end': has_no_end,
        }

    def _compute_slot_interval_from_flow(self, env, flow):
        date_str = flow.get('date')
        time_str = flow.get('selected_time')
        duration_hours = int(flow.get('duration_hours') or 1)

        if not date_str or not time_str:
            return False, False

        tz_name = (
                env.context.get('tz')
                or env.user.tz
                or 'Asia/Bahrain'
        )
        try:
            tz = pytz.timezone(tz_name)
        except Exception:
            tz = pytz.timezone('Asia/Bahrain')

        dt_local = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        dt_localized = tz.localize(dt_local)

        start_dt_utc = dt_localized.astimezone(pytz.UTC).replace(tzinfo=None)
        end_dt_utc = start_dt_utc + timedelta(hours=duration_hours)

        return start_dt_utc, end_dt_utc

    def _is_valid_selected_time(self, config, flow):
        date_str = flow.get('date')
        time_str = flow.get('selected_time')
        if not date_str or not time_str:
            return False

        try:
            duration = int(flow.get('duration_hours') or 1)
        except Exception:
            duration = 1

        day_part = flow.get('day_part') or 'am'

        try:
            selected_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except Exception:
            return False

        slots = self._compute_slots_for_day(config, selected_date, duration, day_part)
        valid_times = {s.get('value') for s in slots if s.get('value')}
        return time_str in valid_times

    def _filter_cleaners_on_holds(self, cleaners, start_dt, end_dt):
        if not cleaners or not start_dt or not end_dt:
            return cleaners

        env = request.env
        Hold = env['online.appointment.slot.hold'].sudo()

        now_utc = fields.Datetime.now()
        sid = getattr(request, "session", None) and request.session.sid or False

        domain = [
            ('cleaner_id', 'in', cleaners.ids),
            ('state', '=', 'on_hold'),
            ('expiry_utc', '>', now_utc),
        ]
        if sid:
            domain.append(('session_id', '!=', sid))

        holds = Hold.search(domain)
        if not holds:
            return cleaners

        start_min = start_dt.hour * 60 + start_dt.minute
        end_min = end_dt.hour * 60 + end_dt.minute
        selected_date = start_dt.date()

        busy_ids = set()

        for h in holds:
            if not h.start_utc or not h.end_utc:
                continue

            hold_start_local = fields.Datetime.context_timestamp(h, h.start_utc)
            hold_end_local = fields.Datetime.context_timestamp(h, h.end_utc)
            if not hold_start_local or not hold_end_local:
                continue

            if (hold_start_local.date() != selected_date
                    and hold_end_local.date() != selected_date):
                continue

            hold_start_min = hold_start_local.hour * 60 + hold_start_local.minute
            hold_end_min = hold_end_local.hour * 60 + hold_end_local.minute

            if hold_end_min > start_min and hold_start_min < end_min:
                busy_ids.add(h.cleaner_id.id)

        return cleaners.filtered(lambda e: e.id not in busy_ids)

    def _send_conversation_message(self, partners, body_html):
        send_conversation_message(partners, body_html)

    def _get_order_backend_link(self, order):
        return get_order_backend_link(order)

    def _notify_admin_online_new_order(self, order):
        if not order:
            return

        env = request.env

        if not getattr(order, "online_appointment_session_id", False):
            return

        Config = env["rental.online.appointment.config"].sudo()
        config = Config.get_config() if hasattr(Config, "get_config") else Config.search([], limit=1)

        if not config or not config.new_order_notify_user_ids:
            return

        notify_partners = config.new_order_notify_user_ids.mapped("partner_id")
        if not notify_partners:
            return

        record_url = self._get_order_backend_link(order)

        body = _(
            "A new online appointment order <strong>%(name)s</strong> "
            "has been created by <strong>%(customer)s</strong>.",
            name=order.name or "",
            customer=(order.partner_id.display_name or ""),
        )
        body += "<br/>%s: <strong>%s</strong>" % (_("Date"),
                                                  fields.Date.to_string(order.booking_date) if hasattr(order,
                                                                                                       "booking_date") else "")
        body += "<br/><a href='%s'>%s</a>" % (record_url, _("View the order"))

        self._send_conversation_message(notify_partners, Markup(body))
