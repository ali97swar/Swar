from odoo import fields, models, api
from odoo.exceptions import ValidationError


class EmployeeUserLogin(models.Model):
    _name = 'employee.user.login'
    _description = "User's Employees Login"

    user_id = fields.Many2one('res.users')
    employee_id = fields.Many2one('hr.employee', string='Employee')
    employee_password = fields.Char(string="Password")

    @api.constrains('employee_password')
    def action_unique_employee_password(self):
        for rec in self:
            check = self.search(
                [('id', '!=', rec.id), ('employee_password', '=ilike', rec.employee_password)])
            if check:
                raise ValidationError('This Password  already exists!!')


class ResUsers(models.Model):
    _inherit = 'res.users'

    employee_login_ids = fields.One2many('employee.user.login', 'user_id', string='Employee', )
