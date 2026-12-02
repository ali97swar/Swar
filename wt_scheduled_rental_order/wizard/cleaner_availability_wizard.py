# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta
from collections import defaultdict
import pytz

from odoo import api, fields, models
from odoo.fields import Command


class RentalCleanerAvailabilityWizard(models.TransientModel):
    _name = 'rental.cleaner.availability.wizard'
    _description = 'Cleaner Availability Wizard'

    date = fields.Date(string="Date", required=True)
    company_id = fields.Many2one('res.company', string="Company", required=True)

    total_cleaners = fields.Integer(string="Total Cleaners", readonly=True)
    available_cleaners = fields.Integer(string="Available (All)", readonly=True)
    on_leave_cleaners = fields.Integer(string="On Leave", readonly=True)
    booked_cleaners = fields.Integer(string="Booked/Reserved (All)", readonly=True)
    free_cleaners = fields.Integer(string="Free (All)", readonly=True)

    available_cleaners_am = fields.Integer(string="Available (AM)", readonly=True)
    available_cleaners_pm = fields.Integer(string="Available (PM)", readonly=True)
    free_cleaners_am = fields.Integer(string="Free (AM)", readonly=True)
    free_cleaners_pm = fields.Integer(string="Free (PM)", readonly=True)
    booked_cleaners_am = fields.Integer(string="Booked/Reserved (AM)", readonly=True)
    booked_cleaners_pm = fields.Integer(string="Booked/Reserved (PM)", readonly=True)

    total_label = fields.Char(string="")

    schedule_stat_ids = fields.One2many('rental.cleaner.availability.schedule.stat',
                                        'wizard_id',
                                        string="By Schedule")

    line_ids = fields.One2many('rental.cleaner.availability.line', 'wizard_id',
                               string="Cleaners")

    def _compute_total_label(self):
        for rec in self:
            rec.total_label = "Total"

    @api.model
    def _utc_range_for_local_date(self, target_date):
        user_tz = pytz.timezone(self.env.user.tz or 'UTC')
        start_local = user_tz.localize(datetime.combine(target_date, time.min))
        end_local = start_local + timedelta(days=1)
        start_utc = start_local.astimezone(pytz.UTC).replace(tzinfo=None)
        end_utc = end_local.astimezone(pytz.UTC).replace(tzinfo=None)
        return start_utc, end_utc

    @api.model
    def _format_order_ref_with_part(self, order, part):
        part = (part or '').upper().strip()
        if part in ('AM', 'PM'):
            return f"{order.name} ({part})"
        return order.name or ''

    @api.model
    def _summarize_labels(self, labels, max_refs=4):
        labels = [l for l in (labels or []) if l]
        if not labels:
            return ''
        if len(labels) <= max_refs:
            return ', '.join(labels)
        return ', '.join(labels[:max_refs]) + f" (+{len(labels) - max_refs})"

    def _empty_vals(self):
        return {
            'total_cleaners': 0,
            'available_cleaners': 0,
            'on_leave_cleaners': 0,
            'booked_cleaners': 0,
            'free_cleaners': 0,
            'available_cleaners_am': 0,
            'available_cleaners_pm': 0,
            'booked_cleaners_am': 0,
            'booked_cleaners_pm': 0,
            'free_cleaners_am': 0,
            'free_cleaners_pm': 0,
            'line_ids': [Command.clear()],
            'schedule_stat_ids': [Command.clear()],
        }

    def _prepare_vals(self, target_date, company):

        Employee = self.env['hr.employee'].sudo()
        cleaners = Employee.search([
            ('company_id', '=', company.id),
            ('is_cleaner', '=', True),
            ('active', '=', True),
        ])

        total = len(cleaners)
        if not cleaners:
            return self._empty_vals()

        # ---------------- LEAVES ----------------
        Leave = self.env['hr.leave'].sudo()
        leaves = Leave.search([
            ('employee_id', 'in', cleaners.ids),
            ('state', '=', 'validate'),
            ('request_date_from', '<=', target_date),
            ('request_date_to', '>=', target_date),
        ])
        leave_by_emp = {leave.employee_id.id: leave for leave in leaves}
        on_leave_ids = set(leave_by_emp.keys())

        # ---------------- SCHEDULES ----------------
        dt_start_utc, dt_end_utc = self._utc_range_for_local_date(target_date)

        # A rental that started on an earlier day but is still running on
        # target_date must count as busy, so match on overlap with the day
        # instead of only on the pickup date.
        Schedule = self.env['sale.rental.schedule'].sudo()
        schedules = Schedule.search([
            ('cleaner_id', 'in', cleaners.ids),
            ('order_id.company_id', '=', company.id),
            ('pickup_date', '<', dt_end_utc),
            '|',
                ('return_date', '>', dt_start_utc),
                ('return_date', '=', False),
        ])

        def _norm_part(part):
            if not part:
                return False
            p = str(part).strip().upper()
            if p in ('AM', 'MORNING'):
                return 'AM'
            if p in ('PM', 'EVENING'):
                return 'PM'
            if p in ('ALL', 'FULL', 'FULL_DAY', 'ALLDAY'):
                return 'ALL'
            return p

        parts_by_emp = defaultdict(dict)
        order_ids = set()

        for sch in schedules:
            if not sch.cleaner_id or not sch.order_id:
                continue
            order_ids.add(sch.order_id.id)
            raw_part = sch.rental_day_part or sch.order_id.rental_day_part
            parts_by_emp[sch.cleaner_id.id][sch.order_id.id] = _norm_part(raw_part)

        orders = self.env['sale.order'].sudo().browse(list(order_ids)).exists()
        orders_map = {o.id: o for o in orders}

        # ---------------- BOOKING INFO ----------------
        # Cancelled orders must never make a cleaner look busy, so the AM/PM
        # parts are filtered here once and reused by every count below.
        valid_parts_by_emp = defaultdict(list)
        booking_info = {}

        for emp in cleaners:
            if emp.id in on_leave_ids:
                booking_info[emp.id] = {'status': 'free', 'labels': []}
                continue

            emp_parts = parts_by_emp.get(emp.id, {})
            labels = []
            valid_orders = []
            for oid, part in emp_parts.items():
                o = orders_map.get(oid)
                if o and o.state != 'cancel':
                    valid_parts_by_emp[emp.id].append(part)
                    valid_orders.append(o)
                    labels.append(self._format_order_ref_with_part(o, part))

            if not valid_orders:
                status = 'free'
            elif any(o.state in ('sale', 'done') for o in valid_orders):
                status = 'booked'
            else:
                status = 'reserved'

            booking_info[emp.id] = {'status': status, 'labels': labels}

        # ---------------- SCHEDULE STATS ----------------
        schedule_field = self.env['hr.employee']._fields.get('schedule')
        schedule_labels = dict(schedule_field.selection) if schedule_field and schedule_field.selection else {}

        schedule_stats = {}
        line_commands = []

        booked_count = free_count = 0
        free_am = free_pm = booked_am = booked_pm = 0

        for emp in cleaners:
            leave = leave_by_emp.get(emp.id)
            sch_key = emp.schedule  # Use actual schedule, not 'no_schedule'

            if sch_key:  # Only track if the employee has a schedule
                if sch_key not in schedule_stats:
                    schedule_stats[sch_key] = {
                        'schedule': sch_key,
                        'schedule_label': schedule_labels.get(sch_key, sch_key),
                        'available_count': 0,
                        'free_count': 0,
                        'booked_count': 0,
                        'free_am': 0,
                        'free_pm': 0,
                        'booked_am': 0,
                        'booked_pm': 0,
                        'available_am': 0,
                        'available_pm': 0,
                    }

            if leave:
                status = 'on_leave'
                booking_status = 'free'
                booking_refs = ''
                free_am_emp = free_pm_emp = booked_am_emp = booked_pm_emp = 0
            else:
                status = 'available'
                info = booking_info.get(emp.id, {})
                booking_status = info.get('status', 'free')
                booking_refs = self._summarize_labels(info.get('labels', []))

                emp_parts = valid_parts_by_emp.get(emp.id, [])
                has_am = any(p in ('AM', 'ALL') for p in emp_parts)
                has_pm = any(p in ('PM', 'ALL') for p in emp_parts)

                free_am_emp = 0 if has_am else 1
                free_pm_emp = 0 if has_pm else 1
                booked_am_emp = 1 if has_am else 0
                booked_pm_emp = 1 if has_pm else 0

                # Grand totals: only cleaners actually on duty are counted.
                booked_count += 1 if booking_status != 'free' else 0
                free_count += 1 if booking_status == 'free' else 0
                free_am += free_am_emp
                free_pm += free_pm_emp
                booked_am += booked_am_emp
                booked_pm += booked_pm_emp

            if sch_key and not leave:
                st = schedule_stats[sch_key]
                st['available_count'] += 1
                st['free_count'] += 1 if booking_status == 'free' else 0
                st['booked_count'] += 1 if booking_status != 'free' else 0
                st['free_am'] += free_am_emp
                st['free_pm'] += free_pm_emp
                st['booked_am'] += booked_am_emp
                st['booked_pm'] += booked_pm_emp
                st['available_am'] += free_am_emp + booked_am_emp
                st['available_pm'] += free_pm_emp + booked_pm_emp

            line_commands.append(Command.create({
                'employee_id': emp.id,
                'schedule': emp.schedule,
                'status': status,
                'booking_status': booking_status,
                'booking_refs': booking_refs,
                'leave_id': leave.id if leave else False,
                'leave_type_id': leave.holiday_status_id.id if leave else False,
                'date_from': leave.request_date_from if leave else False,
                'date_to': leave.request_date_to if leave else False,
            }))

        # ---------------- AGGREGATE ROW (TOTAL) ----------------
        agg = {
            'schedule': None,
            'schedule_label': 'Total No Schedule',
            'available_count': 0,
            'free_count': 0,
            'booked_count': 0,
            'free_am': 0,
            'free_pm': 0,
            'booked_am': 0,
            'booked_pm': 0,
            'available_am': 0,
            'available_pm': 0,
        }

        for st in schedule_stats.values():
            for k in agg:
                if k not in ('schedule', 'schedule_label'):
                    agg[k] += st[k]

        schedule_stats['total'] = agg  # ← total row

        stat_commands = [Command.create(st) for st in schedule_stats.values()]

        return {
            'total_cleaners': total,
            'available_cleaners': total - len(on_leave_ids),
            'on_leave_cleaners': len(on_leave_ids),
            'booked_cleaners': booked_count,
            'free_cleaners': free_count,
            'available_cleaners_am': free_am + booked_am,
            'available_cleaners_pm': free_pm + booked_pm,
            'booked_cleaners_am': booked_am,
            'booked_cleaners_pm': booked_pm,
            'free_cleaners_am': free_am,
            'free_cleaners_pm': free_pm,
            'line_ids': [Command.clear()] + line_commands,
            'schedule_stat_ids': [Command.clear()] + stat_commands,
        }


    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        date = res.get('date') or self.env.context.get('default_date') or fields.Date.context_today(self)
        company_id = res.get('company_id') or self.env.context.get('default_company_id') or self.env.company.id
        company = self.env['res.company'].browse(company_id)
        target_date = fields.Date.to_date(date)
        res.update({'date': target_date, 'company_id': company.id})
        res.update(self._prepare_vals(target_date, company))
        return res

    @api.onchange('date', 'company_id')
    def _onchange_date_company(self):
        for wiz in self:
            if not wiz.date or not wiz.company_id:
                wiz.update(wiz._empty_vals())
                continue
            vals = wiz._prepare_vals(fields.Date.to_date(wiz.date), wiz.company_id)
            wiz.update(vals)


# --------------------------
class RentalCleanerAvailabilityWizardScheduleStat(models.TransientModel):
    _name = 'rental.cleaner.availability.schedule.stat'
    _description = 'Cleaner Availability Schedule Stat'
    _order = 'schedule_label, id'

    wizard_id = fields.Many2one('rental.cleaner.availability.wizard', string="Wizard", ondelete='cascade', required=True)
    schedule = fields.Selection(selection=lambda self: self.env['hr.employee']._fields['schedule'].selection, string="Schedule", readonly=True)
    schedule_label = fields.Char(string="Schedule", readonly=True)
    available_count = fields.Integer(string="Available (All)", readonly=True)
    free_count = fields.Integer(string="Free (All)", readonly=True)
    booked_count = fields.Integer(string="Booked/Reserved (All)", readonly=True)

    free_am = fields.Integer(string="Free (AM)", readonly=True)
    free_pm = fields.Integer(string="Free (PM)", readonly=True)
    booked_am = fields.Integer(string="Booked/Reserved (AM)", readonly=True)
    booked_pm = fields.Integer(string="Booked/Reserved (PM)", readonly=True)
    available_am = fields.Integer(string="Available (AM)", readonly=True)
    available_pm = fields.Integer(string="Available (PM)", readonly=True)
    total_label = fields.Char(string="")


# --------------------------
class RentalCleanerAvailabilityWizardLine(models.TransientModel):
    _name = 'rental.cleaner.availability.line'
    _description = 'Cleaner Availability Wizard Line'
    _order = 'status, schedule, employee_id'

    wizard_id = fields.Many2one('rental.cleaner.availability.wizard', string="Wizard", ondelete='cascade')
    employee_id = fields.Many2one('hr.employee', string="Cleaner", readonly=True)
    schedule = fields.Selection(selection=lambda self: self.env['hr.employee']._fields['schedule'].selection, string="Schedule", readonly=True)
    status = fields.Selection([('available', 'Available'), ('on_leave', 'On Leave')], string="Status", readonly=True)
    booking_status = fields.Selection([('free', 'Free'), ('reserved', 'Reserved'), ('booked', 'Booked')], string="Booked?", readonly=True)
    booking_refs = fields.Char(string="Orders (AM/PM)", readonly=True)
    leave_id = fields.Many2one('hr.leave', string="Leave", readonly=True)
    leave_type_id = fields.Many2one('hr.leave.type', string="Leave Type", readonly=True)
    date_from = fields.Date(string="Leave From", readonly=True)
    date_to = fields.Date(string="Leave To", readonly=True)
