# -*- coding: utf-8 -*-
{
    'name': 'BenefitPay Payment Provider',
    'version': '17.0.1.0.0',
    'category': 'Accounting/Payment Providers',
    'summary': 'FOO BenefitPay Web Checkout SDK – Bahrain',
    'description': """
BenefitPay Payment Provider
============================
Integrates the FOO BenefitPay Web Checkout SDK (InApp.min.js v2.0.5.x)
as an Odoo 17 payment provider.

Features
--------
* Currency hard-locked to BHD (Bahraini Dinar)
* HMAC-SHA256 signing per FOO spec §2.1.3 (KEYVAL mode)
* QR popup via InApp.open() – desktop + mobile
* Mandatory check-status verification after SDK callback
* Sandbox / Production endpoint switching via provider state
* Full error code catalogue (BEN-xx, FOO-xxx, FOO_xxx)
    """,
    'author': 'Hadeel Haidar',
    'license': 'LGPL-3',
    'depends': [
        'payment',
        'website_sale',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/payment_benefitpay_templates.xml',
        'views/payment_provider_views.xml',
        'data/payment_provider_data.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'payment_benefitpay/static/src/libs/InApp.min.js',
            'payment_benefitpay/static/src/js/payment_benefitpay.js',
        ],
    },
    # ── Required by Odoo 17 payment module loader (odoo/modules/loading.py) ──
    # After install : creates the accounting journal for this provider
    # After uninstall: disables the provider so it vanishes from checkout
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'auto_install': False,
    'application': False,
}
