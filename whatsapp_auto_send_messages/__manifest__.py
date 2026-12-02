# -*- coding: utf-8 -*-
{
    'name': 'WhatsApp Auto Send Invoices and Bookings',
    'version': '17.1',
    'summary': 'Automatically send invoices and booking orders to customers via WhatsApp',
    'description': """
        This module automatically sends posted documents to customers via WhatsApp.
    """,
    'category': 'WhatsApp',
    'author': 'Sayed Hassan',
    'depends': ['account', 'sale_renting', 'whatsapp', 'swar_customization'],
    'data': [
        "views/whatsapp_template.xml",
    ],

    'installable': True,
    'application': False,
    'auto_install': False,
}
