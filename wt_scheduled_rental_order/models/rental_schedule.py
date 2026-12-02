# -*- coding: utf-8 -*-
import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from pytz import timezone, UTC

from odoo.osv import expression


class RentalSchedule(models.Model):
    _inherit = 'sale.rental.schedule'

    cutomer_name = fields.Char(string="Customer Name", compute="_compute_customer_address")
    cutomer_address = fields.Char(string="Customer Address", compute="_compute_customer_address")
    cutomer_city = fields.Char(string="Customer City", compute="_compute_customer_address")
    cutomer_phone = fields.Char(string="Customer Phone", compute="_compute_customer_address")
    cutomer_mobile = fields.Char(string="Customer Mobile", compute="_compute_customer_address")
    cutomer_zip = fields.Char(string="Customer ZIP", compute="_compute_customer_address")

    rental_payment_state = fields.Char(string="Rental State", compute="_compute_rental_payment_state")
    color = fields.Integer(compute="_compute_color", readonly=True)

    rental_start_time = fields.Char(string="Rental Start Time", compute="_compute_rental_start_time")
    rental_hours = fields.Float(string="Total Rental Hours", compute="_compute_rental_hours")

    rental_day_part = fields.Selection([('am', 'AM'), ('pm', 'PM')], string="Day Part", readonly=True)

    cleaner_id = fields.Many2one('hr.employee', string="Cleaner", readonly=True,
                                 group_expand="_group_expand_cleaner_id")
    partner_name_nospace = fields.Char(
        string='Partner Name (no spaces)',
        compute='_compute_partner_name_nospace',
       # store=True,           # IMPORTANT: creates the DB column
        index=True,
        search='_search_partner_name_nospace',
    )
    partner_phone_nospace = fields.Char(
        string='Partner Phone (normalized)',
        compute='_compute_partner_phone_nospace',
      #  store=True,  # REQUIRED for Gantt
        index=True,
    )

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None):
        """
        Override _search for the rental schedule report to allow
        searching partner phone/mobile ignoring spaces.
        """
        new_domain = []
        for leaf in domain:
            # Check if we are searching on a phone or mobile field via partner_id
            if (isinstance(leaf, (list, tuple)) and
                    leaf[0] in ('partner_id.phone', 'partner_id.mobile') and
                    isinstance(leaf[2], str)):

                operator = leaf[1]
                value = leaf[2]

                # If searching by digits, we want to match even if DB has spaces
                if any(char.isdigit() for char in value):
                    clean_value = re.sub(r'\D', '', value)

                    # We create a more aggressive domain:
                    # We search for the clean value, OR we add wildcards between every digit
                    # to bypass spaces, dashes, etc., in the database.
                    wildcard_value = '%' + '%'.join(list(clean_value)) + '%'
                    new_domain.append([leaf[0], 'ilike', wildcard_value])
                else:
                    new_domain.append(leaf)
            else:
                new_domain.append(leaf)

        return super()._search(new_domain, offset=offset, limit=limit, order=order)


    @api.depends('partner_id', 'partner_id.phone', 'partner_id.mobile')
    def _compute_partner_phone_nospace(self):
        for rec in self:
            # prefer partner.phone, fallback to partner.mobile, else empty
            phone = rec.partner_id.phone or rec.partner_id.mobile or ''
            # keep digits only; convert to str to be extra-safe
            normalized = re.sub(r'\D+', '', str(phone))
            # set False instead of empty string if you prefer null in DB
            rec.partner_phone_nospace = normalized or False

    @api.depends('partner_id.name')
    def _compute_partner_name_nospace(self):
        """Store a lowercase, whitespace-removed version of partner name."""
        for rec in self:
            name = rec.partner_id.name or ''
            # remove ALL whitespace and lowercase for consistent searching
            rec.partner_name_nospace = ''.join(name.split()).lower()

    @api.model
    def _search_partner_name_nospace(self, operator, value):
        """
        SQL-backed search for efficiency on large partner tables.
        Returns a domain on partner_id.
        """
        if value is None or (isinstance(value, str) and not value.strip()):
            return []

        normalized = ''.join(str(value).split()).lower()
        pattern = f'%{normalized}%'
        cr = self.env.cr
        # Use parameterized SQL to avoid injection
        cr.execute(
            "SELECT id FROM res_partner WHERE replace(lower(name), ' ', '') LIKE %s",
            (pattern,)
        )
        partner_ids = [r[0] for r in cr.fetchall()]
        if not partner_ids:
            # return a domain that yields no results
            return [('partner_id', '=', 0)]
        return [('partner_id', 'in', partner_ids)]

    @api.depends('order_id.order_line.product_uom_qty', 'product_id')
    def _compute_rental_hours(self):

        for rec in self:
            rec.rental_hours = 0.0
            if rec.order_id and rec.product_id:
                # Find the sale order line for this product
                rental_line = rec.order_id.order_line.filtered(
                    lambda line: line.product_id == rec.product_id and line.is_rental
                )
                if rental_line:
                    # The product_uom_qty holds the duration
                    rec.rental_hours = rental_line[0].product_uom_qty

    # @api.model
    # def _group_expand_cleaner_id(self, cleaners, domain, order):
    #     if self.env.context.get('hide_empty_cleaners'):
    #         return cleaners
    #
    #     company = self.env.company
    #     return self.env['hr.employee'].search(
    #         [
    #             ('is_cleaner', '=', True),
    #             '|', ('company_id', '=', company.id), ('company_id', '=', False),
    #         ],
    #         order=order or 'name',
    #     )

    @api.model
    def _group_expand_cleaner_id(self, cleaners, domain, order):
        """
        - If hide_empty_cleaners is True: don't expand, keep only cleaners
          already in the data (only cleaners with bookings).
        - Else:
            - If cleaner_domain is provided in context: use it to
              choose which cleaners to show (even if they have no bookings).
            - Otherwise: show ALL cleaners in the company (current behavior).
        """
        if self.env.context.get('hide_empty_cleaners'):
            return cleaners

        company = self.env.company

        emp_domain = [
            ('is_cleaner', '=', True),
            '|', ('company_id', '=', company.id), ('company_id', '=', False),
        ]

        extra_domain = self.env.context.get('cleaner_domain')
        if extra_domain:
            emp_domain = expression.AND([emp_domain, extra_domain])

        return self.env['hr.employee'].search(emp_domain, order=order or 'name')

    @api.depends("order_id", "order_id.rental_start_date")
    def _compute_rental_start_time(self):
        for rec in self:
            rec.rental_start_time = ""
            if rec.order_id and rec.order_id.rental_start_date:
                user_tz = self.env.user.tz or "UTC"
                user_timezone = timezone(user_tz)

                dt_utc = rec.order_id.rental_start_date.replace(tzinfo=UTC)
                dt_local = dt_utc.astimezone(user_timezone)
                rec.rental_start_time = dt_local.strftime("%I %p")


    @api.depends('order_id')
    def _compute_rental_payment_state(self):
        for rec in self:
            rental_payment_state = ''
            if rec.order_id:
                if (
                    rec.order_id.rental_amount_residual == rec.order_id.amount_total
                    and rec.order_id.amount_total != 0
                ):
                    rental_payment_state = "Not Paid (" + self._format_currency_amount(
                        rec.order_id.rental_amount_residual, rec.order_id.currency_id
                    ) + ")"
                elif rec.order_id.rental_amount_residual == 0:
                    rental_payment_state = "Paid"
                else:
                    rental_payment_state = "Amount Due (" + self._format_currency_amount(
                        rec.order_id.rental_amount_residual, rec.order_id.currency_id
                    ) + ")"

            rec.rental_payment_state = rental_payment_state

    def _format_currency_amount(self, amount, currency_id):
        if currency_id:
            pre = post = u''
            if currency_id.position == 'before':
                pre = u'{symbol}\N{NO-BREAK SPACE}'.format(symbol=currency_id.symbol or '')
            else:
                post = u'\N{NO-BREAK SPACE}{symbol}'.format(symbol=currency_id.symbol or '')
            return u' {pre}{0}{post}'.format(amount, pre=pre, post=post)
        else:
            return str(amount)

    @api.depends('order_id', 'order_id.is_rental_contract')
    def _compute_color(self):
        for rec in self:
            if rec.order_id and rec.order_id.rental_amount_residual == 0:
                rec.color = 5
            elif rec.order_id and rec.order_id.contract_type == 'free':
                rec.color = 1
            elif rec.order_id and rec.order_id.contract_type == 'verbal':
                rec.color = 3
            elif rec.order_id and rec.order_id.is_rental_contract:
                rec.color = 7
            else:
                rec.color = 4

    @api.depends('partner_id')
    def _compute_customer_address(self):
        for rec in self:
            cutomer_address = ''
            cutomer_name = ''
            cutomer_phone = ''
            cutomer_mobile = ''
            cutomer_city = ''
            cutomer_zip = ''
            if rec.partner_id:
                address_list = [
                    rec.partner_id.street,
                    rec.partner_id.street2,
                    rec.partner_id.city,
                    rec.partner_id.state_id.name if rec.partner_id.state_id else False,
                    rec.partner_id.zip,
                    rec.partner_id.country_id.name if rec.partner_id.country_id else False,
                ]
                cutomer_address = ' '.join((part or '') for part in address_list)
                cutomer_city = rec.partner_id.city
                cutomer_name = rec.partner_id.name
                cutomer_phone = rec.partner_id.phone
                cutomer_mobile = rec.partner_id.mobile
                cutomer_zip = rec.partner_id.zip
            rec.cutomer_address = cutomer_address
            rec.cutomer_city = cutomer_city
            rec.cutomer_name = cutomer_name
            rec.cutomer_phone = cutomer_phone
            rec.cutomer_mobile = cutomer_mobile
            rec.cutomer_zip = cutomer_zip


    def write(self, vals):
        if vals.get('pickup_date'):
            self.order_id.rental_start_date = vals.get('pickup_date')
            vals.pop('pickup_date')
        if vals.get('return_date'):
            self.order_id.rental_return_date = vals.get('return_date')
            vals.pop('return_date')

        if vals.get('product_id') and self.product_id.id != vals.get('product_id'):
            order_line = self.order_id.with_context(in_rental_app=True).order_line.filtered(
                lambda l: l.product_id and l.product_id.id == self.product_id.id
            )
            product_id = self.env['product.product'].browse(vals.get('product_id'))
            if order_line:
                order_line.with_context(in_rental_app=True).update({
                    'name': product_id.name,
                    'product_id': product_id.id,
                    'is_product_rentable': True,
                    'is_rental': True,
                })
                order_line._compute_is_rental()
            vals.pop('product_id')
        return super().write(vals)

    def _select(self):
        base_select = super()._select()
        return """
            %s,
            MIN(
                CASE
                    WHEN ((s.rental_start_date AT TIME ZONE 'UTC') AT TIME ZONE 'Asia/Bahrain')::time < TIME '12:00'
                        THEN 'am'
                    ELSE 'pm'
                END
            ) AS rental_day_part,
            t.employee_id AS cleaner_id
        """ % base_select

    def _groupby(self):
        base_groupby = super()._groupby()
        # sale_stock_renting's _groupby() does not return a bare GROUP BY list:
        # it terminates the string with an "ORDER BY sol.id, lot_info.lot_id"
        # clause (so ROW_NUMBER() OVER () AS id is stable). Naively appending
        # our column would extend that ORDER BY instead of the GROUP BY, leaving
        # t.employee_id (selected as cleaner_id) ungrouped -> the view fails to
        # build with "column t.employee_id must appear in the GROUP BY clause".
        # Inject it into the GROUP BY portion, before the ORDER BY.
        if 'ORDER BY' in base_groupby:
            group_part, order_part = base_groupby.split('ORDER BY', 1)
            return "%s,\n            t.employee_id\n        ORDER BY%s" % (
                group_part.rstrip().rstrip(','), order_part)
        return """%s,
            t.employee_id
        """ % base_groupby

    @api.model
    def action_open_cleaner_availability_wizard(self, date=None, company_id=None):
        """Return action to open the availability wizard for the given date."""
        if not date:
            date = fields.Date.context_today(self)

        action = self.env['ir.actions.act_window']._for_xml_id(
            'wt_scheduled_rental_order.action_rental_cleaner_availability_wizard'
        )
        action['context'] = {
            'default_date': date,
            'default_company_id': company_id or self.env.company.id,
        }
        return action

    @api.model
    def get_cleaner_availability_stats(self, date, company_id=None):
        if not date:
            return {
                'total_cleaners': 0,
                'available_cleaners': 0,
                'on_leave_cleaners': 0,
            }

        company = (
            self.env['res.company'].browse(company_id)
            if company_id
            else self.env.company
        )

        target_date = fields.Date.from_string(date)

        Employee = self.env['hr.employee'].sudo()
        cleaners = Employee.search([
            ('company_id', '=', company.id),
            ('is_cleaner', '=', True),
            ('active', '=', True),
        ])

        if not cleaners:
            return {
                'total_cleaners': 0,
                'available_cleaners': 0,
                'on_leave_cleaners': 0,
            }

        Leave = self.env['hr.leave'].sudo()
        leaves = Leave.search([
            ('employee_id', 'in', cleaners.ids),
            ('state', '=', 'validate'),
            ('request_date_from', '<=', target_date),
            ('request_date_to', '>=', target_date),
        ])

        on_leave_ids = set(leaves.mapped('employee_id').ids)
        on_leave = len(on_leave_ids)
        total = len(cleaners)
        available = total - on_leave

        return {
            'total_cleaners': total,
            'available_cleaners': available,
            'on_leave_cleaners': on_leave,
        }