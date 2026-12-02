# -*- coding: utf-8 -*-
{
    'name': "Employee Sales and Contract Commission",
    'summary': """
        Extends Odoo to calculate two types of employee commissions:
        1. Percentage/Range based Sales Commission (Original).
        2. Fixed 2 BHD/Day Commission for Rental Contract Duration (New).
    """,
    'description': """
        This module provides an integrated solution for managing and calculating 
        employee commissions based on sale orders and a new fixed commission based
        on the duration of rental contracts. The commissions are integrated 
        directly into HR Payslips.
    """,
    'author': "Hadeel Haidar",
    'category': 'Human Resources',
    'version': '17.0.1.0.0',
    'depends': ['hr', 'hr_payroll', 'sale_management','sale'],
    'data': [

        'security/ir.model.access.csv',
        'security/contract_commission_security.xml',
        'views/contract_commission_views.xml',
        'views/sale_order_views.xml',

    ],
    'license': 'LGPL-3',
}