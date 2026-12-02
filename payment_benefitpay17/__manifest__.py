# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': "Payment Provider: BenefitPay",
    'version': '17.0',
    'category': 'Accounting/Payment Providers',
    'sequence': 1,
    'summary': "A Bahraini payment provider",
    'description': " ",  # Non-empty string to avoid loading the README file.
    'depends': ['payment'],
    'data': [
        'views/payment_benefit_templates.xml',
        'views/payment_provider_views.xml',
        'data/payment_provider_data.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'license': 'LGPL-3',

}
