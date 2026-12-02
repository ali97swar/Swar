# -*- coding: utf-8 -*-
{
    'name': 'Swar Rental Cleaner Change',
    'summary': 'Change or substitute cleaners on confirmed rental orders without breaking SO-invoice links',
    'version': '17.0.1.0.0',
    'category': 'Sales/Rental',
    'author': 'Sayed Hassan',
    'license': 'LGPL-3',
    'depends': ['sale', 'sale_renting', 'hr', 'swar_customization'],
    'data': [
        'security/ir.model.access.csv',
        'views/sale_order_views.xml',
        'wizard/cleaner_change_wizard.xml',
        'views/cleaner_change_menu.xml',
    ],
    'installable': True,
}
