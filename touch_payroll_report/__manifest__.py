# -*- coding: utf-8 -*-
{
    'name': "Touch Payroll Report",
    'summary': """
        Touch Payroll Report""",
    'description': """
        Touch Payroll Report
    """,
    'author': "Saad Wardany",

    'category': 'payroll',
    'version': '17.0',
    'depends': ['base', 'hr_payroll', 'report_xlsx'],
    'data': [
        'security/ir.model.access.csv',
        'views/payroll_report_wizard.xml',
        'views/pdf_payroll_report.xml',
        'views/paper_format.xml',
    ],

}
