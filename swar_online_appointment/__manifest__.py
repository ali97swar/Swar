{
    'name': 'Swar Online Appointment',
    'version': '17.0.1.0.1',
    'category': 'Services',
    'summary': 'Online rental cleaning appointment configuration & website booking',
    'author': 'Sayed Hassan',
    'website': '',
    'depends': ['base', 'sale', 'sale_renting', 'website', 'portal', 'wt_scheduled_rental_order', 'swar_customization'],

    'data': [
        'security/res_groups.xml',
        'security/ir.model.access.csv',

        'data/ir_cron.xml',

        'views/rental_schedule_city_map.xml',
        'views/online_appointment_config_view.xml',
        'views/online_appointment_slot_hold_views.xml',
        'views/sale_order_views.xml',
        'views/sale_rental_schedule_views.xml',

        'views/online_appointment_portal_templates.xml',
        'views/online_appointment_templates.xml',
    ],

    'assets': {
        'web.assets_frontend': [
            'swar_online_appointment/static/src/js/online_appointment_flow.js',
            'swar_online_appointment/static/src/js/online_appointment_cleaners.js',
            'swar_online_appointment/static/src/js/online_appointment_details.js',
            'swar_online_appointment/static/src/js/portal_reschedule_slots.js',
            'swar_online_appointment/static/src/js/online_change_cleaner.js',

            'swar_online_appointment/static/src/css/online_appointment_flow.css',

        ],
    },

    'installable': True,
    'application': False,
}
