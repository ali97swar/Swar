# -*- coding: utf-8 -*-
import base64
import logging
from collections import defaultdict
from datetime import datetime, time

import pytz

from odoo import models, fields, api, _
from odoo.exceptions import UserError, RedirectWarning, ValidationError

_logger = logging.getLogger(__name__)


class SendRentalScheduleWizard(models.TransientModel):
    _name = 'send.rental.schedule.wizard'
    _description = 'Send Rental Schedule to Drivers via WhatsApp'

    date = fields.Date(
        string='Schedule Date',
        default=lambda self: fields.Date.context_today(self),
        required=True,
    )

    driver_ids = fields.Many2many(
        'hr.employee',
        string='Drivers',
        domain="[('is_driver', '=', True)]",
        help="Select drivers to send schedule. If empty, all drivers with schedules will be used."
    )

    wa_template_id = fields.Many2one(
        'whatsapp.template',
        string='WhatsApp Template',
        required=True,
        domain="[('model', '=', 'sale.rental.schedule')]",
    )

    report_file = fields.Binary("Generated PDF", readonly=True)
    report_file_name = fields.Char("Filename")
    res_model = fields.Char(default='sale.rental.schedule')

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    @api.model
    def _create_schedule_log(self, operation=None, success_drivers=None, failed_drivers=None, errors=None):
        """Create one ir.logging record per operation (Preview / Send / Cron)."""
        success_drivers = success_drivers or []
        failed_drivers = failed_drivers or []
        errors = errors or []

        msg = f"""
================= RENTAL SCHEDULE LOG =================
Operation      : {operation}
Executed By    : {self.env.user.name} ({self.env.user.login})
Schedule Date  : {self.date or fields.Date.today()}
Drivers Sent   : {', '.join([d.name for d in success_drivers]) or 'None'}
Drivers Failed : {', '.join([d.name for d in failed_drivers]) or 'None'}
Total Drivers  : {len(success_drivers) + len(failed_drivers)}
Errors         : {', '.join(errors) if errors else 'None'}
=======================================================
        """.strip()

        self.env['ir.logging'].sudo().create({
            'name': 'Rental Schedule WhatsApp',
            'type': 'server',
            'dbname': self._cr.dbname,
            'level': 'INFO',
            'message': msg,
            'path': __name__,
            'func': operation or '',
            'line': '0',
        })

    @api.model
    def _get_user_timezone(self):
        user = self.env.user
        return pytz.timezone(user.tz or 'UTC')

    def _build_line_signature(self, vals):
        """Compact fingerprint of what is shown in the line (all columns)."""
        parts = [
            vals.get('partner_name') or '',
            vals.get('partner_mobile') or '',
            vals.get('cleaners') or '',
            vals.get('start') or '',
            vals.get('end') or '',
            vals.get('street') or '',
            vals.get('city') or '',
            vals.get('map_location') or '',
            str(vals.get('remaining_hours') or ''),
            vals.get('order_note') or '',
            str(bool(vals.get('is_tool'))),
            vals.get('status') or '',
        ]
        return u'␟'.join(parts)

    # -------------------------------------------------------------------------
    # Defaults / onchange
    # -------------------------------------------------------------------------

    @api.model
    def default_get(self, fields_list):
        result = super().default_get(fields_list)
        context = self.env.context

        selected_date = context.get('default_date') or fields.Date.context_today(self)
        if selected_date:
            start = datetime.combine(selected_date, time.min)
            end = datetime.combine(selected_date, time.max)

            # Include:
            # Confirmed orders (state = sale)
            # Canceled orders that were already sent before (order.last_sent_to_driver != False)
            schedules = self.env['sale.rental.schedule'].search([
                ('order_id.rental_start_date', '>=', start),
                ('order_id.rental_start_date', '<=', end),
                '|',
                ('order_id.state', '=', 'sale'),
                '&',
                ('order_id.state', '=', 'cancel'),
                ('order_id.last_sent_to_driver', '!=', False),
            ])
            if schedules:
                result['driver_ids'] = [(6, 0, schedules.mapped('order_id.driver_id').ids)]

        if context.get('from_send_wizard'):
            result['res_model'] = 'sale.rental.schedule'
            wa_template = self.env['whatsapp.template'].sudo()._find_default_for_model(result['res_model'])
            if wa_template:
                result['wa_template_id'] = wa_template.id
            else:
                if self.env.user.has_group('whatsapp.group_whatsapp_admin'):
                    raise RedirectWarning(
                        _("No approved WhatsApp Templates are available for this model."),
                        self.env.ref('whatsapp.whatsapp_template_action').id,
                        _("Configure Templates"),
                        {'search_default_model': result['res_model']}
                    )
                else:
                    raise ValidationError(_("No approved WhatsApp Templates are available for this model."))

        return result

    @api.onchange('date')
    def _onchange_date(self):
        if not self.date:
            self.driver_ids = False
            return

        start = datetime.combine(self.date, time.min)
        end = datetime.combine(self.date, time.max)

        schedules = self.env['sale.rental.schedule'].search([
            ('order_id.rental_start_date', '>=', start),
            ('order_id.rental_start_date', '<=', end),
            '|',
            ('order_id.state', '=', 'sale'),
            '&',
            ('order_id.state', '=', 'cancel'),
            ('order_id.last_sent_to_driver', '!=', False),
        ])
        self.driver_ids = schedules.mapped('order_id.driver_id')

    @api.onchange('driver_ids')
    def _onchange_driver_ids(self):
        if not self.driver_ids or not self.date:
            return

        start = datetime.combine(self.date, time.min)
        end = datetime.combine(self.date, time.max)

        schedules = self.env['sale.rental.schedule'].search([
            ('order_id.rental_start_date', '>=', start),
            ('order_id.rental_start_date', '<=', end),
            '|',
            ('order_id.state', '=', 'sale'),
            '&',
            ('order_id.state', '=', 'cancel'),
            ('order_id.last_sent_to_driver', '!=', False),
        ])
        domain_drivers = schedules.mapped('order_id.driver_id')
        return {'domain': {'driver_ids': [('id', 'in', domain_drivers.ids)]}}

    def action_send_morning_schedule(self):
        self.ensure_one()
        return self.with_context(from_cron=False).cron_send_driver_schedules('morning')

    def action_send_afternoon_schedule(self):
        self.ensure_one()
        return self.with_context(from_cron=False).cron_send_driver_schedules('afternoon')

    # -------------------------------------------------------------------------
    # Preview (grouped by driver)
    # -------------------------------------------------------------------------

    def action_generate_report_preview(self):
        self.ensure_one()
        success_drivers = []
        failed_drivers = []
        preview_errors = []

        selected_date = self.date
        if not selected_date:
            raise UserError("Please select a date.")

        print_time = fields.Datetime.now()
        generated_report_time = fields.Datetime.context_timestamp(self, print_time)

        start = datetime.combine(selected_date, time.min)
        end = datetime.combine(selected_date, time.max)

        # include sale + canceled (only if previously sent)
        domain = [
            ('order_id.rental_start_date', '>=', start),
            ('order_id.rental_start_date', '<=', end),
            '|',
            ('order_id.state', '=', 'sale'),
            '&',
            ('order_id.state', '=', 'cancel'),
            ('order_id.last_sent_to_driver', '!=', False),
        ]
        schedules = self.env['sale.rental.schedule'].search(domain)
        if not schedules:
            raise UserError("No schedules (confirmed or previously sent & cancelled) found for the selected date.")

        drivers = self.driver_ids or schedules.mapped('order_id.driver_id')
        if not drivers:
            raise UserError("No drivers assigned to schedules on this date.")

        grouped_by_driver = {}
        SaleOrder = self.env['sale.order']

        for driver in drivers:
            driver_schedules = schedules.filtered(lambda s: s.order_id.driver_id == driver).sorted(
                key=lambda s: s.order_id.rental_start_date
            )
            if not driver_schedules:
                continue

            merged_map = defaultdict(lambda: {
                '_order_id': False,
                'order_id': '',
                'partner_name': '',
                'partner_mobile': '',
                'cleaners': [],
                'start': '',
                'end': '',
                'street': '',
                'city': '',
                'map_location': '',
                'remaining_hours': '',
                'order_note': '',
                'is_tool': '',
                'status': '',
                'is_modified': False,
            })

            for s in driver_schedules:
                order = s.order_id
                key = (order.id, order.rental_start_date, order.rental_return_date)
                rental_order = merged_map[key]

                ship_partner = order.partner_shipping_id or order.partner_id

                rental_order['_order_id'] = order.id
                rental_order['order_id'] = order.name
                rental_order['partner_name'] = order.partner_id.name
                rental_order['partner_mobile'] = order.partner_id.mobile
                rental_order['street'] = ship_partner.street
                rental_order['city'] = ship_partner.city
                rental_order['map_location'] = ship_partner.map_location
                rental_order['order_note'] = order.order_note or ''
                rental_order['is_tool'] = order.is_tool or ''
                rental_order['remaining_hours'] = order.remaining_hours or ''
                rental_order['start'] = fields.Datetime.context_timestamp(
                    self, order.rental_start_date
                ).strftime('%I:%M %p')
                rental_order['end'] = fields.Datetime.context_timestamp(
                    self, order.rental_return_date
                ).strftime('%I:%M %p')
                rental_order['status'] = order.state

                if s.product_id.display_name not in rental_order['cleaners']:
                    rental_order['cleaners'].append(s.product_id.display_name)

            merged_schedules = []

            for vals in merged_map.values():
                vals['cleaners'] = ', '.join(vals['cleaners'])

                order_id = vals.get('_order_id')
                order = SaleOrder.browse(order_id) if order_id else False

                current_signature = self._build_line_signature(vals)
                last_signature = order.last_sent_driver_signature if order else False

                vals['is_modified'] = bool(last_signature and last_signature != current_signature)

                merged_schedules.append(vals)

            grouped_by_driver[driver] = merged_schedules

        data = {
            'grouped_by_driver': grouped_by_driver,
            'report_date': self.date.strftime("%d/%m/%Y"),
            'print_time': generated_report_time.strftime("%d/%m/%Y %I:%M:%S %p"),
        }

        report = self.env.ref('rental_schedule_whatsapp.action_driver_rental_schedule_report')
        pdf, _ = report._render_qweb_pdf(report.report_name, res_ids=[], data={'data': data})


        self.write({
            'report_file': base64.b64encode(pdf),
            'report_file_name': f"Rental_Schedule_{self.date}.pdf",
        })

        self._create_schedule_log(
            operation="Preview",
            success_drivers=success_drivers,
            failed_drivers=failed_drivers,
            errors=preview_errors,
        )

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'send.rental.schedule.wizard',
            'view_mode': 'form',
            'res_id': self.id,
            'target': 'new',
        }

    # -------------------------------------------------------------------------
    # Manual Send (full day)
    # -------------------------------------------------------------------------

    def action_send_schedule(self, time_window=False):
        self.ensure_one()

        if not self.date:
            raise UserError("Please select a date.")

        success_drivers = []
        failed_drivers = []
        error_messages = []

        print_time = fields.Datetime.now()
        generated_report_time = fields.Datetime.context_timestamp(self, print_time)

        start = datetime.combine(self.date, time.min)
        end = datetime.combine(self.date, time.max)

        domain = [
            ('order_id.rental_start_date', '>=', start),
            ('order_id.rental_start_date', '<=', end),
            '|',
            ('order_id.state', '=', 'sale'),
            '&',
            ('order_id.state', '=', 'cancel'),
            ('order_id.last_sent_to_driver', '!=', False),
        ]
        schedules = self.env['sale.rental.schedule'].search(domain)

        if not schedules:
            raise UserError("No schedules (confirmed or previously sent & cancelled) found for the selected date.")

        drivers = self.driver_ids or schedules.mapped('order_id.driver_id')
        if not drivers:
            raise UserError("No drivers assigned to schedules on this date.")

        SaleOrder = self.env['sale.order']

        for driver in drivers:
            driver_schedules = schedules.filtered(lambda s: s.order_id.driver_id == driver).sorted(
                key=lambda s: s.order_id.rental_start_date
            )
            if not driver_schedules:
                continue

            first_schedule = driver_schedules[0]

            formatted_map = defaultdict(lambda: {
                '_order_id': False,
                'order_id': '',
                'partner_name': '',
                'partner_mobile': '',
                'cleaners': [],
                'start': '',
                'end': '',
                'street': '',
                'city': '',
                'map_location': '',
                'remaining_hours': '',
                'order_note': '',
                'is_tool': '',
                'status': '',
                'is_modified': False,
                '_signature': '',
            })

            for s in driver_schedules:
                order = s.order_id
                key = (order.id, order.rental_start_date, order.rental_return_date)
                rental_order = formatted_map[key]

                ship_partner = order.partner_shipping_id or order.partner_id

                rental_order['_order_id'] = order.id
                rental_order['order_id'] = order.name
                rental_order['partner_name'] = order.partner_id.name
                rental_order['partner_mobile'] = order.partner_id.mobile
                rental_order['street'] = ship_partner.street
                rental_order['city'] = ship_partner.city
                rental_order['map_location'] = ship_partner.map_location
                rental_order['order_note'] = order.order_note or ''
                rental_order['is_tool'] = order.is_tool or ''
                rental_order['remaining_hours'] = order.remaining_hours or ''
                rental_order['start'] = fields.Datetime.context_timestamp(
                    self, order.rental_start_date
                ).strftime('%I:%M %p')
                rental_order['end'] = fields.Datetime.context_timestamp(
                    self, order.rental_return_date
                ).strftime('%I:%M %p')
                rental_order['status'] = order.state

                if s.product_id.display_name not in rental_order['cleaners']:
                    rental_order['cleaners'].append(s.product_id.display_name)

            formatted_schedules = []
            order_signatures = {}

            for vals in formatted_map.values():
                vals['cleaners'] = ', '.join(vals['cleaners'])

                order_id = vals.get('_order_id')
                order = SaleOrder.browse(order_id) if order_id else False

                current_signature = self._build_line_signature(vals)
                last_signature = order.last_sent_driver_signature if order else False

                vals['is_modified'] = bool(last_signature and last_signature != current_signature)
                vals['_signature'] = current_signature

                if order:
                    order_signatures[order.id] = current_signature

                formatted_schedules.append(vals)

            if not formatted_schedules:
                continue

            report = self.env.ref('rental_schedule_whatsapp.action_drivers_rental_schedule_per_driver_report')
            pdf, _ = report.sudo()._render_qweb_pdf(
                report.report_name,
                res_ids=[],
                data={
                    'schedules': formatted_schedules,
                    'driver': driver,
                    'report_date': self.date.strftime("%d/%m/%Y"),
                    'print_time': generated_report_time.strftime("%d/%m/%Y %I:%M:%S %p"),
                    'time_window': time_window,
                }
            )

            attachment = self.env['ir.attachment'].sudo().create({
                'name': f"Rental_Schedule_{driver.name}_{self.date}.pdf",
                'type': 'binary',
                'datas': base64.b64encode(pdf),
                'res_model': 'sale.rental.schedule',
                'res_id': first_schedule.id,
                'mimetype': 'application/pdf',
            })

            try:
                composer = self.env['whatsapp.composer'].sudo().with_context({
                    'active_model': 'sale.rental.schedule',
                }).create({
                    'res_model': 'sale.rental.schedule',
                    'res_ids': [first_schedule.id],
                    'wa_template_id': self.wa_template_id.id,
                    'attachment_id': attachment.id,
                })

                composer.action_send_whatsapp_template()
                success_drivers.append(driver)
                _logger.info(f"[MANUAL] WhatsApp successfully sent to {driver.name}")

                for order in driver_schedules.mapped('order_id'):
                    sig = order_signatures.get(order.id, '')
                    vals_to_write = {'last_sent_to_driver': print_time}
                    if sig:
                        vals_to_write['last_sent_driver_signature'] = sig
                    order.write(vals_to_write)

            except Exception as e:
                failed_drivers.append(driver)
                error_messages.append(f"{driver.name}: {str(e)}")
                _logger.exception(f"[MANUAL] Error sending WhatsApp to driver {driver.name}: {str(e)}")

        self._create_schedule_log(
            operation="Manual Send (Full Day)",
            success_drivers=success_drivers,
            failed_drivers=failed_drivers,
            errors=error_messages,
        )

        return True

    # -------------------------------------------------------------------------
    # Cron (morning / afternoon)
    # -------------------------------------------------------------------------


    def cron_send_driver_schedules(self, time_window):
        success_drivers = []
        failed_drivers = []
        error_messages = []

        _logger.info(f"[CRON/MANUAL] cron_send_driver_schedules for: {time_window}")

        if time_window not in ['morning', 'afternoon']:
            _logger.error("[CRON/MANUAL] Invalid time window")
            return

        ctx_from_cron = self.env.context.get('from_cron', True)
        if (not ctx_from_cron) and self and len(self) == 1 and self.date:
            target_date = self.date
        else:
            target_date = fields.Date.today()

        print_time = fields.Datetime.now()
        generated_report_time = fields.Datetime.context_timestamp(self, print_time)

        if time_window == 'morning':
            start_time = time(6, 0, 0)
            end_time = time(12, 0, 0)
        else:
            start_time = time(12, 1, 0)
            end_time = time(18, 0, 0)

        user_tz = self._get_user_timezone()
        localized_start = user_tz.localize(datetime.combine(target_date, start_time)).astimezone(pytz.UTC)
        localized_end = user_tz.localize(datetime.combine(target_date, end_time)).astimezone(pytz.UTC)

        domain = [
            ('order_id.rental_start_date', '>=', localized_start),
            ('order_id.rental_start_date', '<=', localized_end),
            '|',
            ('order_id.state', '=', 'sale'),
            '&',
            ('order_id.state', '=', 'cancel'),
            ('order_id.last_sent_to_driver', '!=', False),
        ]
        schedules = self.env['sale.rental.schedule'].search(domain)
        if not schedules:
            _logger.info(f"[CRON/MANUAL] No schedules found for {time_window} window on {target_date}.")
            return

        drivers = schedules.mapped('order_id.driver_id')
        if not drivers:
            _logger.info(f"[CRON/MANUAL] No drivers assigned to schedules for {time_window} on {target_date}.")
            return

        wa_template = self.env['whatsapp.template'].sudo()._find_default_for_model('sale.rental.schedule')
        if not wa_template:
            _logger.error("[CRON/MANUAL] No approved WhatsApp Template configured for sale.rental.schedule.")
            return

        SaleOrder = self.env['sale.order']

        for driver in drivers:
            driver_schedules = schedules.filtered(lambda s: s.order_id.driver_id == driver).sorted(
                key=lambda s: s.order_id.rental_start_date
            )
            if not driver_schedules:
                continue

            first_schedule = driver_schedules[0]

            formatted_map = defaultdict(lambda: {
                '_order_id': False,
                'order_id': '',
                'partner_name': '',
                'partner_mobile': '',
                'cleaners': [],
                'start': '',
                'end': '',
                'street': '',
                'city': '',
                'map_location': '',
                'remaining_hours': '',
                'order_note': '',
                'is_tool': '',
                'status': '',
                'is_modified': False,
                '_signature': '',
            })

            for s in driver_schedules:
                order = s.order_id
                key = (order.id, order.rental_start_date, order.rental_return_date)
                rental_order = formatted_map[key]

                ship_partner = order.partner_shipping_id or order.partner_id

                rental_order['_order_id'] = order.id
                rental_order['order_id'] = order.name
                rental_order['partner_name'] = order.partner_id.name
                rental_order['partner_mobile'] = order.partner_id.mobile
                rental_order['street'] = ship_partner.street
                rental_order['city'] = ship_partner.city
                rental_order['map_location'] = ship_partner.map_location
                rental_order['order_note'] = order.order_note or ''
                rental_order['is_tool'] = order.is_tool or ''
                rental_order['remaining_hours'] = order.remaining_hours or ''
                rental_order['start'] = fields.Datetime.context_timestamp(
                    self, order.rental_start_date
                ).strftime('%I:%M %p')
                rental_order['end'] = fields.Datetime.context_timestamp(
                    self, order.rental_return_date
                ).strftime('%I:%M %p')
                rental_order['status'] = order.state

                if s.product_id.display_name not in rental_order['cleaners']:
                    rental_order['cleaners'].append(s.product_id.display_name)

            formatted_schedules = []
            order_signatures = {}

            for vals in formatted_map.values():
                vals['cleaners'] = ', '.join(vals['cleaners'])

                order_id = vals.get('_order_id')
                order = SaleOrder.browse(order_id) if order_id else False

                current_signature = self._build_line_signature(vals)
                last_signature = order.last_sent_driver_signature if order else False

                vals['is_modified'] = bool(last_signature and last_signature != current_signature)
                vals['_signature'] = current_signature

                if order:
                    order_signatures[order.id] = current_signature

                formatted_schedules.append(vals)

            if not formatted_schedules:
                continue

            report = self.env.ref('rental_schedule_whatsapp.action_drivers_rental_schedule_per_driver_report')
            pdf, _ = report.sudo()._render_qweb_pdf(
                report.report_name,
                res_ids=[],
                data={
                    'schedules': formatted_schedules,
                    'driver': driver,
                    'report_date': target_date.strftime("%d/%m/%Y"),
                    'print_time': generated_report_time.strftime("%d/%m/%Y %I:%M:%S %p"),
                    'time_window': time_window,
                }
            )

            attachment = self.env['ir.attachment'].sudo().create({
                'name': f"Rental_Schedule_{driver.name}_{target_date}_{time_window}.pdf",
                'type': 'binary',
                'datas': base64.b64encode(pdf),
                'res_model': 'sale.rental.schedule',
                'res_id': first_schedule.id,
                'mimetype': 'application/pdf',
            })

            try:
                composer = self.env['whatsapp.composer'].sudo().with_context({
                    'active_model': 'sale.rental.schedule',
                }).create({
                    'res_model': 'sale.rental.schedule',
                    'res_ids': [first_schedule.id],
                    'wa_template_id': wa_template.id,
                    'attachment_id': attachment.id,
                })

                composer.action_send_whatsapp_template()
                success_drivers.append(driver)
                _logger.info(f"[CRON/MANUAL] WhatsApp successfully sent to {driver.name} for {target_date} {time_window}")

                for order in driver_schedules.mapped('order_id'):
                    sig = order_signatures.get(order.id, '')
                    vals_to_write = {'last_sent_to_driver': print_time}
                    if sig:
                        vals_to_write['last_sent_driver_signature'] = sig
                    order.write(vals_to_write)

            except Exception as e:
                failed_drivers.append(driver)
                error_messages.append(f"{driver.name}: {str(e)}")
                _logger.exception(f"[CRON/MANUAL] Exception while sending WhatsApp to {driver.name}: {str(e)}")

        self._create_schedule_log(
            operation=f"Cron Auto Send ({time_window})" if ctx_from_cron else f"Manual Time-Window Send ({time_window})",
            success_drivers=success_drivers,
            failed_drivers=failed_drivers,
            errors=error_messages,
        )
