# -*- coding: utf-8 -*-
from datetime import datetime, timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError

import logging

_logger = logging.getLogger(__name__)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    online_appointment_payment_required = fields.Boolean(
        string="Online Appointment Payment Required",
        help="Technical flag used by the Online Appointment website flow.",
    )
    online_appointment_payment_state = fields.Selection(
        [
            ('no_payment', 'No Payment'),
            ('pending', 'Pending'),
            ('paid', 'Paid'),
            ('cancelled', 'Cancelled'),
        ],
        string="Online Appointment Payment State",
        default='no_payment',
        tracking=True,
    )
    online_appointment_payment_deadline = fields.Datetime(
        string="Online Appointment Payment Deadline",
        tracking=True,
    )
    online_appointment_session_id = fields.Char(
        string="Online Appointment Session ID",
        help="Website session ID used to link slot holds to this order.",
    )

    # --- Booleans for what the portal user can do ---

    online_can_cancel = fields.Boolean(
        string="Can Cancel Online",
        compute="_compute_online_appointment_actions",
        store=False,
    )
    online_can_reschedule = fields.Boolean(
        string="Can Reschedule Online",
        compute="_compute_online_appointment_actions",
        store=False,
    )
    online_can_change_cleaner = fields.Boolean(
        string="Can Change Cleaner Online",
        compute="_compute_online_appointment_actions",
        store=False,
    )

    online_appointment_reminder_sent = fields.Boolean(
        string="Online Appointment Reminder Sent",
        default=False,
        copy=False,
    )

    online_reminder_period_ar = fields.Char(string="Reminder Period (AR)", compute="_compute_online_reminder_period",
                                            store=False)
    online_reminder_period_en = fields.Char(string="Reminder Period (EN)", compute="_compute_online_reminder_period",
                                            store=False)

    def _compute_online_reminder_period(self):
        Config = self.env['rental.online.appointment.config'].sudo()

        for order in self:
            config = Config.with_company(order.company_id).get_config()
            evening_start = float((config.evening_start_hour or 14.0) if config else 14.0)
            ar = 'صباحاً'
            en = 'morning'

            txt = (order.booking_from_hour or '').strip()
            try:
                hh, mm = txt.split(':', 1)
                hour_float = float(int(hh)) + (float(int(mm[:2])) / 60.0)
            except Exception:
                hour_float = 8.0

            if hour_float >= evening_start:
                ar = 'مساءً'
                en = 'afternoon'

            order.online_reminder_period_ar = ar
            order.online_reminder_period_en = en

    # -------------------------------------------------------------------------
    # Helper: detect online appointment
    # -------------------------------------------------------------------------
    def _is_online_appointment(self):
        self.ensure_one()
        if getattr(self, 'online_appointment_session_id', False):
            return True
        return False

    # -------------------------------------------------------------------------
    # Helper: get start datetime
    # -------------------------------------------------------------------------
    def _get_online_appointment_start(self):
        """
        Return the booking start datetime for this online appointment order.

        We use:
        - booking_date (Date)
        - booking_from_hour (Char, expected format 'HH:MM')
        """
        self.ensure_one()

        if not getattr(self, 'booking_date', False) or not getattr(self, 'booking_from_hour', False):
            return False

        txt = (self.booking_from_hour or '').strip()
        if ':' not in txt:
            return False

        try:
            hhmm = txt[:5]
            start_time = datetime.strptime(hhmm, "%H:%M").time()
        except Exception:
            return False

        return datetime.combine(self.booking_date, start_time)

    # -------------------------------------------------------------------------
    # Helper: get configured cancellation window (hours)
    # -------------------------------------------------------------------------
    def _get_cancellation_config_hours(self):
        """Get the configured cancellation window (hours before start)."""
        Config = self.env['rental.online.appointment.config'].sudo()
        config = Config.get_config()
        return config.cancellation_hours_before or 0.0

    # -------------------------------------------------------------------------
    # Helper: check paid / in-payment invoices
    # -------------------------------------------------------------------------
    def _online_appointment_has_paid_invoice(self):
        """
        Returns True if the sale order has any posted customer invoice
        that is in payment or paid.
        """
        self.ensure_one()
        invoices = self.invoice_ids.filtered(
            lambda m: m.move_type == 'out_invoice' and m.state == 'posted'
        )
        return any(inv.payment_state in ('in_payment', 'paid') for inv in invoices)

    # -------------------------------------------------------------------------
    # Compute flags for cancel / reschedule / cleaner change
    # -------------------------------------------------------------------------
    @api.depends('state', 'booking_date', 'booking_from_hour', 'invoice_ids.payment_state')
    def _compute_online_appointment_actions(self):
        Config = self.env['rental.online.appointment.config'].sudo()
        for order in self:
            if not order._is_online_appointment():
                order.online_can_cancel = False
                order.online_can_reschedule = False
                order.online_can_change_cleaner = False
                continue

            state_ok = order.state in ('draft', 'sent', 'sale')

            start_dt = order._get_online_appointment_start()
            is_upcoming = bool(start_dt and start_dt > fields.Datetime.now())

            order.online_can_cancel = bool(state_ok and is_upcoming)

            # Check cancellation window for reschedule / cleaner change
            time_ok = False
            if state_ok and is_upcoming and start_dt:
                config = Config.with_company(order.company_id).get_config()
                if config:
                    hours_before = config.cancellation_hours_before or 0.0
                    if hours_before:
                        delta_hours = (start_dt - fields.Datetime.now()).total_seconds() / 3600.0
                        time_ok = delta_hours >= hours_before
                    else:
                        time_ok = True

            allow = bool(state_ok and is_upcoming and time_ok)
            order.online_can_reschedule = bool(allow)
            order.online_can_change_cleaner = bool(allow)

    # -------------------------------------------------------------------------
    # Shared low-level checker
    # -------------------------------------------------------------------------
    def _check_online_appointment_base_allowed(self, action_label):
        """
        Shared checks for cancel / reschedule / cleaner change.
        Raises UserError if not allowed.
        """
        now = fields.Datetime.now()
        hours_before = self._get_cancellation_config_hours()

        for order in self:
            if not order._is_online_appointment():
                # Non-online orders: let internal flows handle them,
                # but from portal side we should never be here.
                continue

            if order._online_appointment_has_paid_invoice():
                raise UserError(_(
                    "You cannot %(action)s this booking because it has a paid or in-payment invoice. "
                    "Please contact us to modify or refund this booking.",
                    action=action_label,
                ))

            if order.state not in ('draft', 'sent', 'sale'):
                raise UserError(_(
                    "You can only %(action)s confirmed or quotation bookings.",
                    action=action_label,
                ))

            start_dt = order._get_online_appointment_start()
            if not start_dt:
                raise UserError(_(
                    "This booking has no valid date/time and cannot be handled online. "
                    "Please contact us."
                ))

            if hours_before:
                delta_hours = (start_dt - now).total_seconds() / 3600.0
                if delta_hours < hours_before:
                    raise UserError(_(
                        "You can no longer %(action)s this booking online. "
                        "Changes are allowed only at least %(hours)s hours before the visit.",
                        action=action_label,
                        hours=hours_before,
                    ))

    # -------------------------------------------------------------------------
    # CAN CANCEL?
    # -------------------------------------------------------------------------
    def _check_online_appointment_cancel_allowed(self):
        for order in self:
            if not order._is_online_appointment():
                continue

            if order.state not in ('draft', 'sent', 'sale'):
                raise UserError(_("You can only cancel active bookings."))

            start_dt = order._get_online_appointment_start()
            if not start_dt:
                raise UserError(_("This booking has no valid date/time. Please contact us."))

            if start_dt <= fields.Datetime.now():
                raise UserError(_("You cannot cancel a past booking."))

    def _online_appointment_can_cancel(self):
        self.ensure_one()
        try:
            self._check_online_appointment_cancel_allowed()
        except UserError:
            return False
        return True

    # -------------------------------------------------------------------------
    # CAN RESCHEDULE?
    # -------------------------------------------------------------------------
    def _check_online_appointment_reschedule_allowed(self):
        """Enforce reschedule policy (same window as cancel)."""
        self._check_online_appointment_base_allowed(_('reschedule'))

    def _online_appointment_can_reschedule(self):
        self.ensure_one()
        try:
            self._check_online_appointment_reschedule_allowed()
        except UserError:
            return False
        return True

    # -------------------------------------------------------------------------
    # CAN CHANGE CLEANER?
    # -------------------------------------------------------------------------
    def _check_online_appointment_change_cleaner_allowed(self):
        """Enforce cleaner change policy (same window as cancel)."""
        self._check_online_appointment_base_allowed(_('change the cleaner for'))

    def _online_appointment_can_change_cleaner(self):
        self.ensure_one()
        try:
            self._check_online_appointment_change_cleaner_allowed()
        except UserError:
            return False
        return True

    # -------------------------------------------------------------------------
    # CANCEL for portal
    # -------------------------------------------------------------------------
    def action_online_appointment_cancel(self):
        for order in self:
            order._check_online_appointment_cancel_allowed()

            now = fields.Datetime.now()
            start_dt = order._get_online_appointment_start()
            hours_before = float(order._get_cancellation_config_hours() or 0.0)
            eligible = True
            if hours_before and start_dt:
                delta_hours = (start_dt - now).total_seconds() / 3600.0
                eligible = bool(delta_hours >= hours_before)

            order._action_cancel()

            if getattr(order, 'online_appointment_payment_required', False):
                order.online_appointment_payment_state = 'cancelled'

            if hours_before:
                if eligible:
                    order.message_post(body=_(
                        "Customer cancelled from portal. Policy: eligible (>= %(hours)s hours before visit). "
                        "Refund handling is outside Odoo.",
                        hours=hours_before,
                    ))
                else:
                    order.message_post(body=_(
                        "Customer cancelled from portal. Policy: NOT eligible (< %(hours)s hours before visit). "
                        "Refund handling is outside Odoo.",
                        hours=hours_before,
                    ))

        return True

    # -------------------------------------------------------------------------
    # CRON: auto-cancel unpaid pending orders (keep as is)
    # -------------------------------------------------------------------------
    def _cron_cancel_unpaid_online_appointment_orders(self):
        """Cancel unpaid online appointment orders whose deadline has passed."""
        now = fields.Datetime.now()
        orders = self.search([
            ('online_appointment_payment_required', '=', True),
            ('online_appointment_payment_state', '=', 'pending'),
            ('online_appointment_payment_deadline', '!=', False),
            ('online_appointment_payment_deadline', '<=', now),
            ('state', 'in', ('draft', 'sent')),
        ])

        Hold = self.env['online.appointment.slot.hold'].sudo()
        for order in orders:
            order.action_cancel()
            order.online_appointment_payment_state = 'cancelled'

            if order.online_appointment_session_id:
                holds = Hold.search([
                    ('session_id', '=', order.online_appointment_session_id),
                    ('state', '=', 'on_hold'),
                    ('expiry_utc', '>', fields.Datetime.now()),
                ])
                holds.write({
                    'state': 'expired',
                    'active': False,
                })

    # -------------------------------------------------------------------------
    # REMINDERS - CRON (WITH DEBUG PER ORDER)
    # -------------------------------------------------------------------------
    @api.model
    def _cron_send_online_appointment_reminders(self):
        env = self.env
        Config = env['rental.online.appointment.config'].sudo()
        config = Config.get_config()
        if not config:
            _logger.info("Reminder cron: NO CONFIG found, exiting.")
            return

        if not config.reminder_enabled:
            _logger.info("Reminder cron: reminders DISABLED in config %s", config.id)
            return

        reminder_hours = float(config.reminder_hours_before or 0.0)
        window_minutes = int(config.reminder_window_minutes or 0)
        if window_minutes <= 0:
            _logger.info("Reminder cron: invalid reminder window (minutes=%s).", window_minutes)
            return

        channel = config.reminder_channel or 'both'
        send_email = channel in ('email', 'both') and bool(config.reminder_email_template_id)
        send_whatsapp = channel in ('whatsapp', 'both') and bool(config.reminder_whatsapp_template_id)

        if not (send_email or send_whatsapp):
            _logger.info(
                "Reminder cron: no valid channels (email=%s whatsapp=%s) or templates missing.",
                send_email, send_whatsapp
            )
            return

        now_utc = fields.Datetime.now()
        target_dt = now_utc + timedelta(hours=reminder_hours)
        delta = timedelta(minutes=window_minutes)
        window_start = target_dt - delta
        window_end = target_dt + delta

        _logger.info(
            "Reminder cron START: now=%s target=%s window=[%s -> %s] company=%s (id=%s) channel=%s",
            now_utc, target_dt, window_start, window_end,
            config.company_id.name, config.company_id.id, channel
        )

        domain = [
            ('company_id', '=', config.company_id.id),
            ('online_appointment_session_id', '!=', False),
            # Confirmed bookings only. A booking is confirmed once its payment
            # (advance from the backend, or full payment online) is done, which
            # runs action_confirm -> state 'sale'. Draft/pending/cancelled are
            # excluded. The balance still owed after the service is irrelevant.
            ('state', '=', 'sale'),
            ('online_appointment_reminder_sent', '=', False),
            ('rental_start_date', '>=', window_start),
            ('rental_start_date', '<=', window_end),
        ]
        orders = env['sale.order'].sudo().search(domain)

        _logger.info("Reminder cron: found %s orders in window.", len(orders))
        if not orders:
            return

        evening_start = float(config.evening_start_hour or 14.0)

        for order in orders:
            period_ar = 'صباحاً'
            period_en = 'morning'

            hour_float = None
            if order.booking_from_hour:
                try:
                    hh, mm = (order.booking_from_hour or '').strip()[:5].split(':')
                    hour_float = float(int(hh)) + (float(int(mm)) / 60.0)
                except Exception:
                    hour_float = None

            if hour_float is None and order.rental_start_date:
                local_dt = fields.Datetime.context_timestamp(env.user, order.rental_start_date)
                hour_float = float(local_dt.hour) + (float(local_dt.minute) / 60.0)

            if hour_float is not None and hour_float >= evening_start:
                period_ar = 'مساءً'
                period_en = 'afternoon'

            if send_email:
                try:
                    partner = order.partner_id
                    tmpl = config.reminder_email_template_id.sudo().with_context(
                        lang=(partner.lang or env.user.lang),
                        reminder_period_ar=period_ar,
                        reminder_period_en=period_en,
                    )
                    tmpl.send_mail(order.id, force_send=True, raise_exception=False)
                    _logger.info("Reminder cron: Email sent for %s (id=%s).", order.name, order.id)
                except Exception as e:
                    _logger.exception("Reminder cron: Email FAILED for %s (id=%s): %s", order.name, order.id, e)

            if send_whatsapp:
                try:
                    wa_template = config.reminder_whatsapp_template_id.sudo()
                    composer = env['whatsapp.composer'].sudo().create({
                        'wa_template_id': wa_template.id,
                        'res_model': 'sale.order',
                        'res_ids': [order.id],
                    })
                    composer.with_context(
                        active_id=order.id,
                        active_model='sale.order',
                    ).action_send_whatsapp_template()
                    _logger.info("Reminder cron: WhatsApp sent for %s (id=%s).", order.name, order.id)
                except Exception as e:
                    _logger.exception("Reminder cron: WhatsApp FAILED for %s (id=%s): %s", order.name, order.id, e)

            order.online_appointment_reminder_sent = True
            _logger.info("Reminder cron: Order %s (id=%s) marked reminder_sent=True.", order.name, order.id)

    # -------------------------------------------------------------------------
    # SINGLE REMINDER SEND
    # -------------------------------------------------------------------------
    def _send_online_appointment_reminder(self, config=None):
        self.ensure_one()

        if not self.online_appointment_session_id:
            self._log_online_appointment_reminder(
                channel='both',
                status='skipped',
                details='not an online booking (no session id)',
            )
            return

        if not config:
            Config = self.env['rental.online.appointment.config'].sudo()
            config = Config.get_config()

        if not config or not config.reminder_enabled:
            self._log_online_appointment_reminder(
                channel='both',
                status='skipped',
                details='reminders disabled or no config',
            )
            return

        partner = self.partner_id
        if not partner:
            self._log_online_appointment_reminder(
                channel='both',
                status='skipped',
                details='no partner on order',
            )
            return

        evening_start = float(config.evening_start_hour or 14.0)
        period_ar = 'صباحاً'
        period_en = 'morning'

        hour_float = None
        if self.booking_from_hour:
            try:
                hh, mm = (self.booking_from_hour or '').strip()[:5].split(':')
                hour_float = float(int(hh)) + (float(int(mm)) / 60.0)
            except Exception:
                hour_float = None

        if hour_float is None and self.rental_start_date:
            local_dt = fields.Datetime.context_timestamp(self.env.user, self.rental_start_date)
            hour_float = float(local_dt.hour) + (float(local_dt.minute) / 60.0)

        if hour_float is not None and hour_float >= evening_start:
            period_ar = 'مساءً'
            period_en = 'afternoon'

        channel = config.reminder_channel or 'both'
        send_email = channel in ('email', 'both')
        send_whatsapp = channel in ('whatsapp', 'both')

        sent_any = False

        if send_email:
            if not config.reminder_email_template_id:
                self._log_online_appointment_reminder(
                    channel='email',
                    status='skipped',
                    details='no email template in config',
                )
            else:
                try:
                    tmpl = config.reminder_email_template_id.with_context(
                        lang=partner.lang or self.env.user.lang,
                        reminder_period_ar=period_ar,
                        reminder_period_en=period_en,
                    )
                    # raise_exception=False so cron doesn't break
                    tmpl.send_mail(self.id, force_send=True, raise_exception=False)

                    self._log_online_appointment_reminder(
                        channel='email',
                        status='sent',
                        details='template_id=%s' % config.reminder_email_template_id.id,
                    )
                    sent_any = True
                except Exception as e:
                    self._log_online_appointment_reminder(
                        channel='email',
                        status='failed',
                        details='error=%s' % e,
                    )
                    _logger.exception("Failed to send email reminder for order %s", self.name)

        if send_whatsapp:
            if not config.reminder_whatsapp_template_id:
                self._log_online_appointment_reminder(
                    channel='whatsapp',
                    status='skipped',
                    details='no whatsapp template in config',
                )
            elif not partner.mobile:
                self._log_online_appointment_reminder(
                    channel='whatsapp',
                    status='skipped',
                    details='partner has no mobile',
                )
            elif 'whatsapp.api' not in self.env:
                self._log_online_appointment_reminder(
                    channel='whatsapp',
                    status='failed',
                    details='whatsapp.api model not found',
                )
            else:
                try:
                    wa_api = self.env['whatsapp.api'].sudo()

                    wa_api.action_send_whatsapp_template(
                        config.reminder_whatsapp_template_id,
                        partner.mobile,
                        model='sale.order',
                        res_id=self.id,
                    )

                    self._log_online_appointment_reminder(
                        channel='whatsapp',
                        status='sent',
                        details='wa_template_id=%s' % config.reminder_whatsapp_template_id.id,
                    )
                    sent_any = True
                except Exception as e:
                    self._log_online_appointment_reminder(
                        channel='whatsapp',
                        status='failed',
                        details='error=%s' % e,
                    )
                    _logger.exception("Failed to send WhatsApp reminder for order %s", self.name)

        if sent_any:
            self.online_appointment_reminder_sent = True
            self.message_post(body=_("Visit reminder sent to the customer (portal online appointment)."))
        else:
            self.message_post(body=_("Visit reminder was NOT sent (all channels skipped/failed)."))

    # ------------------------------------------------------------
    # LOG HELPER FOR REMINDERS
    # ------------------------------------------------------------
    def _log_online_appointment_reminder(self, channel, status, details=None):
        """
        Main log used when we actually send / fail / skip a reminder.
        """
        self.ensure_one()
        env = self.env

        msg_parts = [
            "Reminder %s" % (status or '-'),
            "DB=%s" % env.cr.dbname,
            "Company=%s" % (self.company_id.display_name or '-'),
            "Order=%s (id=%s)" % (self.name or '-', self.id),
            "Channel=%s" % channel,
        ]
        if details:
            msg_parts.append("Details=%s" % details)

        message = " | ".join(msg_parts)

        env['ir.logging'].sudo().create({
            'name': 'online_appointment_reminder',
            'type': 'server',
            'dbname': env.cr.dbname,
            'level': 'INFO',
            'message': message,
            'path': 'swar_online_appointment.reminder',
            'func': '_cron_send_online_appointment_reminders',
            'line': '0',
        })
        _logger.info(message)

    def _log_online_appointment_reminder_debug(self, decision, reason):
        """
        Extra debug line per order:
        decision = 'yes' or 'no'
        reason   = text explaining why.
        """
        self.ensure_one()
        env = self.env

        message = "Order %s (id=%s) %s => %s" % (
            self.name or '-',
            self.id,
            (decision or '').upper(),
            reason or '',
        )

        env['ir.logging'].sudo().create({
            'name': 'online_appointment_reminder_debug',
            'type': 'server',
            'dbname': env.cr.dbname,
            'level': 'INFO',
            'message': message,
            'path': 'swar_online_appointment.reminder.debug',
            'func': '_cron_send_online_appointment_reminders',
            'line': '0',
        })
        _logger.info(message)

   
