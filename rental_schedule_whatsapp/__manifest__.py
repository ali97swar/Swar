# -*- coding: utf-8 -*-
{
    'name': 'Rental Schedule WhatsApp Sender',
    'version': '1.0',
    'summary': 'Send confirmed rental schedules to drivers via WhatsApp',
    'description': """
This module allows sending PDF reports of rental delivery schedules to drivers through WhatsApp.
Each driver receives their assigned orders (by location and time) on a selected date.
    """,
    'category': 'Custom',
    'author': 'Sayed Hassan',
    'depends': ['base', 'hr', 'sale_management', 'wt_scheduled_rental_order', 'sale_renting', 'whatsapp', 'swar_customization'],
    'data': [
        'security/ir.model.access.csv',
        'views/rental_schedule_wizard.xml',
        'reports/report_drivers_rental_schedule_preview.xml',
        'reports/report_drivers_rental_schedule_per_driver.xml',
        'data/cron.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
