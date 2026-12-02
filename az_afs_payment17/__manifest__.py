{
    'name': "Payment Provider: Afs",
    'version': '17.0',
    'depends': ['account', 'payment'],
    'author': "AZ Consulting",
    'category': 'Contacts',
    'description': """
     Afs Payment Gateway
    """,
    'license': 'LGPL-3',
    'data': [
        'views/payment_acquirer_views.xml',
        'views/payment_afs_templates.xml',
        'views/checkout_payment_page.xml',
        'data/payment_acquirer_data.xml',
    ],

    'assets': {
        'web.assets_backend': [
            # 'az_afs_payment17/static/src/js/checkout.js',
            'az_afs_payment17/static/src/js/afs_checkout.js',
            # 'az_afs_payment17/static/src/js/afs_payment.js',
        ],
        
    },
}