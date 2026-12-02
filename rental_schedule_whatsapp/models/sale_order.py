# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    last_sent_to_driver = fields.Datetime(string="Last Sent To Driver",
                                          help="Last time this order's schedule was sent to the driver via WhatsApp.",
                                          copy=False)

    last_sent_driver_signature = fields.Char(string="Last Sent Driver Signature",
                                             help="Technical signature of the last schedule data sent to the driver.")
