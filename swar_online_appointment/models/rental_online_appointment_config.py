from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class RentalOnlineAppointmentConfig(models.Model):
    _name = 'rental.online.appointment.config'
    _description = 'Online Appointment Configuration'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _rec_name = 'company_id'

    active = fields.Boolean(
        string="Active",
        default=True,
        tracking=True,
        help="Only one active configuration per company is allowed."
    )

    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
        tracking=True,
    )

    morning_start_hour = fields.Float(
        string="Morning Start (hours)",
        default=8.0,
        help="Start time for morning shift, in hours (e.g. 8.0 = 08:00).",
        tracking=True,
    )
    morning_end_hour = fields.Float(
        string="Morning End (hours)",
        default=12.0,
        help="End time for morning shift, in hours (e.g. 12.0 = 12:00).",
        tracking=True,
    )

    evening_start_hour = fields.Float(
        string="Evening Start (hours)",
        default=14.0,
        help="Start time for evening shift, in hours (e.g. 14.0 = 14:00).",
        tracking=True,
    )
    evening_end_hour = fields.Float(
        string="Evening End (hours)",
        default=18.0,
        help="End time for evening shift, in hours (e.g. 18.0 = 18:00).",
        tracking=True,
    )

    period_ids = fields.One2many(
        'rental.online.appointment.period',
        'config_id',
        string="Special Periods",
    )

    arrival_flexibility_minutes = fields.Integer(
        string="Arrival Flexibility (minutes)",
        default=30,
        help="Shown to customers as ±X minutes around the selected time.",
        tracking=True,
    )

    cancellation_hours_before = fields.Integer(
        string="Free Cancellation Before (hours)",
        default=24,
        help="Number of hours before the visit where free cancellation is allowed.",
        tracking=True,
    )

    slot_interval_minutes = fields.Integer(
        string="Slot Interval (minutes)",
        default=15,
        help="Time between two starting slots (e.g. 15 = 08:00, 08:15, 08:30...).",
        tracking=True
    )

    slot_order_state_filter = fields.Selection(
        [
            ('confirmed_only', 'Only confirmed orders (Sale / Done)'),
            ('draft_and_confirmed', 'Draft + confirmed orders'),
        ],
        string="Slot availability based on",
        default='confirmed_only',
        help="Decide which orders will block cleaner availability when generating slots.",
    )

    min_hours_before_slot = fields.Float(
        string="Minimum notice (hours)",
        default=2.0,
        help="Hide any slots that start sooner than this many hours from now.",
        tracking=True
    )

    tool_product_id = fields.Many2one(
        'product.product',
        string="Tools Product",
        tracking=True,
        domain=[('sale_ok', '=', True)],
        help="Product used to charge tools per hour. Its sale price will be shown on the website."
    )

    delivery_product_id = fields.Many2one(
        'product.product',
        string="Delivery Product",
        tracking=True,
        domain=[('sale_ok', '=', True)],
        help="Product used to charge delivery. Its sale price will be added to the estimated total."
    )

    online_tax_id = fields.Many2one(
        'account.tax',
        string="Online Order Tax",
        tracking=True,
        domain="[('type_tax_use', '=', 'sale'), ('company_id', '=', company_id)]",
        help="Tax applied to online appointment order lines and the website price "
             "breakdown. When set, it overrides each product's own tax. This is "
             "expected to be a price-EXCLUDED tax, so the catalog price is treated "
             "as the net base and the tax is added on top. Leave empty to use the "
             "product's default tax."
    )

    use_location_based_schedule = fields.Boolean(
        string="Auto-select Closest Schedule by Customer Location",
        default=False,
        tracking=True,
        help="If enabled, Step 2 will auto-filter cleaners based on the customer's city/state "
             "using the City / Schedule Mapping."
    )

    slot_hold_minutes = fields.Integer(
        string="Slot Hold (minutes)",
        default=15,
        help="How long to reserve a slot for a customer before they confirm payment.",
        tracking=True
    )

    payment_mode = fields.Selection(
        [
            ('none', 'No Online Payment'),
            ('full', 'Full Payment (100%)'),
            ('partial', 'Partial Payment (%)'),
        ],
        string="Online Payment Mode",
        default='none',
        tracking=True,
        help=(
            "How much the customer must pay online when confirming an appointment:\n"
            "- No Online Payment: booking is confirmed without payment.\n"
            "- Full Payment: 100% of the order total must be paid online.\n"
            "- Partial Payment: a percentage of the order total must be paid online."
        )
    )

    payment_partial_percent = fields.Float(
        string="Partial Payment (%)",
        help="Used only when payment mode is 'Partial'. Percentage of the total "
             "order amount that must be paid online.",
        tracking=True
    )

    payment_deadline_minutes = fields.Integer(
        string="Payment Deadline (minutes)",
        default=15,
        help="Number of minutes the customer has to pay before the booking is automatically cancelled.",
        tracking=True
    )

    new_order_notify_user_ids = fields.Many2many(
        "res.users",
        "rental_online_new_order_notify_rel",
        "config_id",
        "user_id",
        string="Users to notify on NEW online orders",
        help="These users will receive a Discuss message whenever a new "
             "online (website) appointment order is created.",
        tracking=True
    )

    change_order_notify_user_ids = fields.Many2many(
        "res.users",
        "rental_online_change_order_notify_rel",
        "config_id",
        "user_id",
        string="Users to notify on CHANGED/CANCELLED online orders",
        help="These users will receive a Discuss message whenever an online "
             "appointment is rescheduled, cleaner is changed, or it is cancelled.",
        tracking=True
    )

    reminder_enabled = fields.Boolean(
        string="Enable Visit Reminders",
        help="If enabled, the system will send reminders before the visit time "
             "for online appointments.",
        tracking=True
    )
    reminder_hours_before = fields.Float(
        string="Hours Before Visit",
        default=24.0,
        help="How many hours before the visit start the reminder should be sent.",
        tracking=True
    )
    reminder_window_minutes = fields.Integer(
        string="Reminder Window (minutes)",
        default=30,
        help="Time window used by the cron to match bookings that should get "
             "a reminder. Example: 30 minutes.",
        tracking=True
    )
    reminder_channel = fields.Selection(
        [
            ('email', 'Email only'),
            ('whatsapp', 'WhatsApp only'),
            ('both', 'Email & WhatsApp'),
        ],
        string="Reminder Channel",
        default='both',
        tracking=True
    )
    reminder_email_template_id = fields.Many2one(
        'mail.template',
        string="Reminder Email Template",
        domain="[('model', '=', 'sale.order')]",
        help="Email template used for online appointment reminders.",
        tracking=True
    )
    reminder_whatsapp_template_id = fields.Many2one(
        'whatsapp.template',
        string="Reminder WhatsApp Template",
        help="WhatsApp template used for online appointment reminders.",
        tracking=True
    )

    # ------------------------------------------------------------------
    # Constraints & business rules
    # ------------------------------------------------------------------
    @api.constrains('active', 'company_id')
    def _check_unique_active_per_company(self):
        """
        Ensure only ONE active config per company.
        """
        for rec in self:
            if rec.active and rec.company_id:
                others = self.search([
                    ('id', '!=', rec.id),
                    ('company_id', '=', rec.company_id.id),
                    ('active', '=', True),
                ], limit=1)
                if others:
                    raise ValidationError(_(
                        "Only one active online appointment configuration is allowed "
                        "per company. Please archive the other configuration first."
                    ))

    @api.model
    def create(self, vals):
        """
        On create, if record is active (or active not specified), enforce the uniqueness
        per company with a clear error.
        """
        company_id = vals.get('company_id') or self.env.company.id
        is_active = vals.get('active', True)
        if is_active:
            existing = self.search([
                ('company_id', '=', company_id),
                ('active', '=', True),
            ], limit=1)
            if existing:
                raise ValidationError(_(
                    "There is already an active configuration for this company (%s).\n\n"
                    "Please archive the existing one before creating a new active configuration."
                ) % (existing.company_id.display_name,))
        return super().create(vals)

    # ------------------------------------------------------------------
    # Helper to fetch "the" config for current company
    # ------------------------------------------------------------------
    @api.model
    def get_config(self):
        """
        Helper to get the config for the current company.

        Priority:
          1) Active config for this company (if any)
          2) Any config for this company (e.g. archived)
        Returns False if no config exists.
        """
        company = self.env.company

        # Prefer active config
        config = self.search([
            ('company_id', '=', company.id),
            ('active', '=', True),
        ], limit=1)

        if not config:
            # Fallback: any config (e.g. you archived the only one)
            config = self.search([('company_id', '=', company.id)], limit=1)

        return config
