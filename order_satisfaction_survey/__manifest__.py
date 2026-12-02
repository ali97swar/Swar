# -*- coding: utf-8 -*-
{
    "name": "Sale Order Satisfaction Survey",
    "summary": "Send customer satisfaction survey after invoice payment (SO-based).",
    "version": "17.0",
    "category": "Sales",
    "author": "Sayed Hassan",
    "license": "LGPL-3",
    "depends": ["sale_renting", "sale_management", "survey", "account", "website"],
    "data": [
        "security/ir.model.access.csv",
        "data/survey.xml",
        "views/survey_link_views.xml",
        "views/sale_order_views.xml",
        "views/survey_user_input_views.xml",
        # "views/account_payment_views.xml",
    ],
    "installable": True,
}
