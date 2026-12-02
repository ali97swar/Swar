# -*- coding: utf-8 -*-
{
    'name': "Swar Rental Contract Deletion",

    'summary': "A new easy way added to remove the Contract 'Related Rental Orders'",

    'author': "Sayed Hassan",
    'version': '0.1',

    'depends': ['base', 'sale', 'sale_renting'],
    'data': [
        'security/rental_contract_deletion_group.xml',
        'security/ir.model.access.csv',
        'wizard/rental_contract_deletion.xml',
    ],

}

