# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class RentalOnlineAppointmentPeriod(models.Model):
    _name = 'rental.online.appointment.period'
    _description = 'Online Appointment Special Period'
    _order = 'sequence, date_start, id'

    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)

    name = fields.Char(required=True)
    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
    )
    config_id = fields.Many2one(
        'rental.online.appointment.config',
        required=True,
        ondelete='cascade',
    )

    date_start = fields.Date(required=True)
    date_end = fields.Date(required=True)

    morning_start_hour = fields.Float(
        string="Morning Start (hours)",
        default=8.0,
    )
    morning_end_hour = fields.Float(
        string="Morning End (hours)",
        default=12.0,
    )
    evening_start_hour = fields.Float(
        string="Evening Start (hours)",
        default=14.0,
    )
    evening_end_hour = fields.Float(
        string="Evening End (hours)",
        default=18.0,
    )

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        for rec in self:
            if rec.date_start and rec.date_end and rec.date_start > rec.date_end:
                raise ValidationError(_("Start date must be before end date."))

            if not rec.date_start or not rec.date_end:
                continue

            overlap = self.search([
                ('id', '!=', rec.id),
                ('config_id', '=', rec.config_id.id),
                ('company_id', '=', rec.company_id.id),
                ('active', '=', True),
                ('date_start', '<=', rec.date_end),
                ('date_end', '>=', rec.date_start),
            ], limit=1)

            if overlap:
                raise ValidationError(_(
                    "This period overlaps with another special period (%s)."
                ) % (overlap.name or overlap.display_name))

    @api.constrains(
        'morning_start_hour',
        'morning_end_hour',
        'evening_start_hour',
        'evening_end_hour',
    )
    def _check_hours(self):
        for rec in self:
            if rec.morning_start_hour >= rec.morning_end_hour:
                raise ValidationError(_("Morning start must be before morning end."))
            if rec.evening_start_hour >= rec.evening_end_hour:
                raise ValidationError(_("Evening start must be before evening end."))
