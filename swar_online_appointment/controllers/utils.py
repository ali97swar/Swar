# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta

import pytz

from odoo import fields, _
from odoo.http import request

from markupsafe import Markup


def get_effective_hours(config, selected_date):
    """Return morning/evening start/end hours for a given date, considering special periods."""
    env = request.env

    morning_start = 8.0
    morning_end = 12.0
    evening_start = 14.0
    evening_end = 18.0

    if config:
        morning_start = config.morning_start_hour or morning_start
        morning_end = config.morning_end_hour or morning_end
        evening_start = config.evening_start_hour or evening_start
        evening_end = config.evening_end_hour or evening_end

    company = (config.company_id if config else env.company)
    Period = env['rental.online.appointment.period'].sudo()
    period = Period.search([
        ('company_id', '=', company.id),
        ('active', '=', True),
        ('date_start', '<=', selected_date),
        ('date_end', '>=', selected_date),
    ], order='sequence, date_start, id', limit=1)

    if period:
        morning_start = period.morning_start_hour
        morning_end = period.morning_end_hour
        evening_start = period.evening_start_hour
        evening_end = period.evening_end_hour

    return {
        'morning_start': morning_start,
        'morning_end': morning_end,
        'evening_start': evening_start,
        'evening_end': evening_end,
    }


def country_flag_emoji(code):
    """Convert a 2-letter country code to a flag emoji."""
    if not code or len(code) != 2:
        return ''
    code = code.upper()
    base = ord('\U0001F1E6')
    try:
        return (
            chr(base + ord(code[0]) - ord('A')) +
            chr(base + ord(code[1]) - ord('A'))
        )
    except Exception:
        return ''


def float_to_time(hour_float):
    """Convert a float hour (e.g. 8.30 or 8.5) to a time object."""
    h = int(hour_float or 0.0)
    frac = abs((hour_float or 0.0) - h)

    minutes_decimal = int(round(frac * 60))
    minutes_hhmm = int(round(frac * 100))

    use_hhmm = False
    if 0 <= minutes_hhmm <= 59:
        if minutes_decimal not in (0, 15, 30, 45) and abs(minutes_hhmm - minutes_decimal) >= 2:
            use_hhmm = True

    m = minutes_hhmm if use_hhmm else minutes_decimal
    if m >= 60:
        h += 1
        m = 0
    return time(h, m, 0)


def parse_hhmm(txt):
    """Parse a 'HH:MM' string into a time object, or return None."""
    txt = (txt or '').strip()
    if not txt or ':' not in txt:
        return None
    try:
        hhmm = txt[:5]
        return datetime.strptime(hhmm, "%H:%M").time()
    except Exception:
        return None


def send_conversation_message(partners, body_html):
    """Send a Discuss DM to each partner individually.

    Uses the current user as author when logged in, otherwise falls back
    to OdooBot so that public/portal-triggered messages still have a
    valid author_id.

    channel_get() creates a 1-to-1 DM channel (max 2 people), so we
    iterate over each partner to avoid the "Create a group instead" error.
    """
    env = request.env
    if not partners:
        return

    if hasattr(partners, "ids"):
        partner_ids = partners.ids
    else:
        partner_ids = partners or []

    if not partner_ids:
        return

    user = env.user
    if user._is_public():
        author_partner_id = env.ref('base.partner_root').id
    else:
        author_partner_id = user.partner_id.id

    Channel = env["discuss.channel"].sudo()

    for pid in partner_ids:
        channel = Channel.channel_get([pid])
        channel.message_post(
            body=body_html,
            author_id=author_partner_id,
            partner_ids=[pid],
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )


def get_order_backend_link(order):
    """Return a backend link URL for a sale order."""
    base_url = request.env["ir.config_parameter"].sudo().get_param("web.base.url")
    return "%s/web#id=%s&model=sale.order&view_type=form" % (base_url, order.id)


def get_local_tz():
    """Return a pytz timezone from context, user, or default to Asia/Bahrain."""
    env = request.env
    tz_name = (
        env.context.get('tz')
        or env.user.tz
        or 'Asia/Bahrain'
    )
    try:
        return pytz.timezone(tz_name)
    except Exception:
        return pytz.timezone('Asia/Bahrain')
