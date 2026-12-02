# -*- coding: utf-8 -*-
import logging
from datetime import timedelta

import pytz

from odoo import api, fields, models
from odoo.http import request

_logger = logging.getLogger(__name__)


class OnlineAppointmentSlotHold(models.Model):
    _name = "online.appointment.slot.hold"
    _description = "Online Appointment Slot Hold"
    _order = "start_utc"

    cleaner_id = fields.Many2one(
        "hr.employee",
        string="Cleaner",
        required=True,
        index=True,
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Customer",
        index=True,
    )
    sale_order_id = fields.Many2one(
        "sale.order",
        string="Sale Order",
        index=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company.id,
        index=True,
    )
    state = fields.Selection(
        [
            ("on_hold", "On Hold"),
            ("consumed", "Consumed"),
            ("expired", "Expired"),
            ("cancelled", "Cancelled"),
        ],
        string="State",
        default="on_hold",
        tracking=True,
        index=True,
    )
    session_id = fields.Char("Session ID", index=True)

    # Stored in UTC, naive
    start_utc = fields.Datetime("Start", required=True, index=True)
    end_utc = fields.Datetime("End", required=True, index=True)
    expiry_utc = fields.Datetime("Expiry", required=True, index=True)

    # Displayed in Bahrain (or user) timezone
    start_local = fields.Datetime(
        "Start (Local)",
        compute="_compute_local_times",
        store=True,
    )
    end_local = fields.Datetime(
        "End (Local)",
        compute="_compute_local_times",
        store=True,
    )

    active = fields.Boolean(default=True)

    _sql_constraints = [
        (
            "check_start_before_end",
            "CHECK(start_utc < end_utc)",
            "The start datetime must be before the end datetime.",
        ),
    ]

    # ------------------------------------------------------------
    # Local time (Bahrain) display
    # ------------------------------------------------------------
    @api.depends("start_utc", "end_utc")
    def _compute_local_times(self):
        """
        Convert UTC datetimes to Bahrain (or user/company) timezone
        for display in the form/list views.
        """
        for rec in self:
            if not rec.start_utc or not rec.end_utc:
                rec.start_local = False
                rec.end_local = False
                continue

            # Prefer company timezone, then user, then Bahrain as default
            tz_name = (
                rec.env.context.get("tz")
                or (rec.company_id and rec.company_id.partner_id.tz)
                or rec.env.user.tz
                or "Asia/Bahrain"
            )
            try:
                tz = pytz.timezone(tz_name)
            except Exception:
                tz = pytz.timezone("Asia/Bahrain")

            start = rec.start_utc.replace(tzinfo=pytz.UTC).astimezone(tz)
            end = rec.end_utc.replace(tzinfo=pytz.UTC).astimezone(tz)

            # Store as naive local for Odoo UI
            rec.start_local = start.replace(tzinfo=None)
            rec.end_local = end.replace(tzinfo=None)

    # ------------------------------------------------------------
    # Public API used by controller
    # ------------------------------------------------------------
    @api.model
    def hold_slot_for_cleaners(self, flow, cleaners, start_dt_utc, end_dt_utc):
        """
        Create / refresh slot holds for the given cleaners.

        - One record per cleaner + session + slot.
        - TTL taken from ir.config_parameter:
            swar_online_appointment.slot_hold_minutes  (default 15)
        - Expiry is computed from *now* (we just want to protect
          the slot while the user is on review/payment).
        """
        if not cleaners or not start_dt_utc or not end_dt_utc:
            return self

        env = self.env
        company = env.company

        session = getattr(request, "session", None)
        session_id = session and session.sid or False

        # TTL in minutes
        icp = env["ir.config_parameter"].sudo()
        ttl = icp.get_param("swar_online_appointment.slot_hold_minutes", "15")
        try:
            ttl = int(ttl)
        except Exception:
            ttl = 15
        if ttl <= 0:
            ttl = 15

        now_utc = fields.Datetime.now()
        expiry_utc = now_utc + timedelta(minutes=ttl)

        start_s = fields.Datetime.to_string(start_dt_utc)
        end_s = fields.Datetime.to_string(end_dt_utc)
        expiry_s = fields.Datetime.to_string(expiry_utc)

        res = self.browse()
        for cleaner in cleaners:
            # kill older holds for this cleaner+session
            existing = self.search([
                ("company_id", "=", company.id),
                ("cleaner_id", "=", cleaner.id),
                ("session_id", "=", session_id),
                ("state", "=", "on_hold"),
            ])
            if existing:
                existing.write({"state": "expired", "active": False})

            vals = {
                "company_id": company.id,
                "cleaner_id": cleaner.id,
                "session_id": session_id,
                "start_utc": start_s,
                "end_utc": end_s,
                "expiry_utc": expiry_s,
                "state": "on_hold",
                "active": True,
            }

            # attach customer if logged in
            user = env.user
            if not user._is_public() and user.partner_id:
                vals["partner_id"] = user.partner_id.id

            res |= self.create(vals)

        _logger.info(
            "Online appointment: created %s slot-hold(s) for cleaners %s, "
            "session=%s, slot=%s–%s, expiry=%s",
            len(res), cleaners.ids, session_id, start_s, end_s, expiry_s,
        )
        return res

    @api.model
    def consume_for_session(self, session_id, sale_order):
        """
        After a successful booking, mark the holds for this session
        as consumed and attach the sale order.
        """
        if not session_id or not sale_order:
            return

        holds = self.search([
            ("session_id", "=", session_id),
            ("company_id", "=", sale_order.company_id.id),
            ("state", "=", "on_hold"),
        ])
        if holds:
            holds.write({
                "state": "consumed",
                "sale_order_id": sale_order.id,
            })

    # ------------------------------------------------------------
    # Cron: clean expired holds
    # ------------------------------------------------------------
    @api.model
    def _cron_cleanup_expired(self):
        now_utc = fields.Datetime.now()
        records = self.search([
            ("state", "=", "on_hold"),
            ("expiry_utc", "<", now_utc),
        ])
        if records:
            _logger.info(
                "Online appointment: expiring %s slot-hold(s) (cron cleanup)",
                len(records),
            )
            records.write({"state": "expired", "active": False})
