# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'WT Scheduled Rental Order',
    'version': '17.0.0.1',
    'category': 'Sales/Rental',
    'summary': '',
    'description': '''Scheduled Rental Order
    ''',
    'author': 'Warlock Technologies Pvt Ltd.',
    'website': 'http://warlocktechnologies.com',
    'support': 'support@warlocktechnologies.com',
    'depends': ['base', 'website','mail','web_gantt','sale','sale_renting','sale_subscription', 'sale_project', 'sale_timesheet'],
    'data': [
       "security/ir.model.access.csv",
       "data/week_days_data.xml",
        'views/hr_employee_views.xml',
        "views/rental_schedule_views.xml",
       "views/sale_order.xml",
       "views/product_template_view.xml",
       "wizard/sale_rental_order_create_wizard.xml",
       "wizard/sale_rental_order_cancel_details_view.xml",
       "wizard/cleaner_availability_wizard_views.xml",
       "views/res_config_settings.xml",
       "views/sale_order_search_rental_day_part.xml",
       "views/sale_rental_schedule_search_rental_day_part.xml",
    ],
    'images': [],
    'assets': {
    	'web.assets_backend': [
    		"/wt_scheduled_rental_order/static/src/js/views/gantt/gantt_renderer.js",
    		"/wt_scheduled_rental_order/static/src/js/views/gantt/gantt_view.js",
            "/wt_scheduled_rental_order/static/src/js/views/gantt/gantt_popover.js",
            "/wt_scheduled_rental_order/static/src/js/views/gantt/book_button.js",
            "/wt_scheduled_rental_order/static/src/js/views/gantt/cleaner_availability.js",
            "/wt_scheduled_rental_order/static/src/xml/views/gantt/gantt_renderer.xml",
            "/wt_scheduled_rental_order/static/src/xml/views/gantt/gantt_popover.xml",
            "/wt_scheduled_rental_order/static/src/xml/views/gantt/gantt_cleaner_stats.xml",

            "/wt_scheduled_rental_order/static/src/scss/gantt_style.scss",
    	],
    },
    'application': True,
    'installable': True,
    'auto_install': False,
    'license': 'OPL-1',
    'external_dependencies': {
    },
}