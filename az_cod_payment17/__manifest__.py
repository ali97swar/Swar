{
    'name': 'Payment Provider: Cash on Delivery',
    'version': '17.0',
    'category': 'Hidden',
    'sequence': 350,
    'license': 'LGPL-3',
    'summary': "A payment provider for running fake payment flows for Cash on Delivery purposes.",
    'description': " ",
    'depends': ['payment'],
    'data': [
        'views/payment_cod_templates.xml',
        'views/payment_token_views.xml',
        'views/payment_transaction_views.xml',

        'data/payment_method_data.xml',
        'data/payment_provider_data.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'assets': {
        'web.assets_frontend': [
            'az_cod_payment17/static/src/js/**/*',
        ],
    },
}
