# -*- coding: utf-8 -*-
{
    'name': "Swar Customization",

    'summary': """ 
        """,
    'description': """
        Swar Customization
    """,
    'website': '',
    'support': '',
    'version': '0.1',
    'depends': ['base', 'hr', 'wt_scheduled_rental_order', 'report_xlsx', 'account'],

    'data': [
        'security/ir.model.access.csv',
        'security/security.xml',
        'views/res_users.xml',
        'views/sale_rental_order_create_wizard_inherit.xml',
        'views/sale_order_form.xml',
        'views/res_partner.xml',
        'wizard/employee_rental_wizard.xml',
        'wizard/advance_payment_wizard.xml',
        'reports/xlsx_rental_report_action.xml',
        'reports/inherit_payroll_report.xml',
        'reports/pdf_rental_employee_report.xml',
        'views/inherit_hr_payroll_form.xml',
        'views/account_payment_views.xml',
    ],

    'assets': {
        'web.report_assets_common': [
            'swar_customization/static/src/css/rtl.css',

        ],
    }

}
