# -*- coding: utf-8 -*-
from odoo import _, api, fields, models

class WeekDays(models.Model):
	_name = "week.days"

	name = fields.Char(string="Name")
	day_name = fields.Selection([
        ('sunday', 'Sunday'),
        ('monday', 'Monday'),
        ('tuesday', 'Tuesday'),
        ('wednesday', 'Wednesday'),
        ('thursday', 'Thursday'),
        ('friday', 'Friday'),
        ('saturday', 'Saturday')
    ])