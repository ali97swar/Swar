# -*- coding: utf-8 -*-
from odoo import fields, models


class RentalCityArea(models.Model):
    _name = 'rental.city.area'
    _description = 'City / Area'


    name = fields.Char(string="City / Area", required=True)
    company_id = fields.Many2one(
        'res.company',
        string="Company",
        default=lambda self: self.env.company,
    )


class RentalScheduleCityMap(models.Model):
    _name = 'rental.schedule.city.map'
    _description = 'City/Area to Schedule Mapping'
    _order = 'sequence, id'

    active = fields.Boolean(string="Active", default=True)

    def _schedule_selection(self):
        """Reuse the schedule selection from hr.employee."""
        emp_field = self.env['hr.employee']._fields.get('schedule')
        if emp_field and getattr(emp_field, 'selection', False):
            return emp_field.selection
        return []

    company_id = fields.Many2one(
        'res.company',
        string="Company",
        required=True,
        default=lambda self: self.env.company,
    )

    sequence = fields.Integer(default=10)

    schedule = fields.Selection(
        selection=_schedule_selection,
        string="Schedule",
        required=True,
        help="One of your 4 schedules: dumistan, qalali, jidali, karbabad.",
    )

    state_id = fields.Many2one(
        'res.country.state',
        string="State/Region",
        help="Used as a fallback if city match is not found.",
    )

    city_ids = fields.Many2many(
        'rental.city.area',
        'rental_schedule_city_area_rel',
        'map_id',
        'city_id',
        string="Cities / Areas",
        help="List of cities/areas mapped to this schedule.",
    )

    name = fields.Char(
        string="Label",
        help="Optional label, e.g. 'Manama areas → Dumistan schedule'.",
    )
