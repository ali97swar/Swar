# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, Command, fields, models, _

class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _timesheet_create_task(self, project):
        task = super(SaleOrderLine, self)._timesheet_create_task(project)
        self.env['account.analytic.line'].create({
            'name': self.name,
            'task_id': task.id,
            'unit_amount': self.product_uom_qty,
            'employee_id': self.product_id.employee_id.id
        })
        return task