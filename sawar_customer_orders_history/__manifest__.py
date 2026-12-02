{
    "name": "Customer Orders & Invoices History",
    "summary": "Adds transaction history & counts on contacts",
    "description": """ Customer Orders & Invoices History Adds to res.partner:
    - Counts of Sales Orders and Customer Invoices/Refunds
    - Total due amount (outstanding balance)
    - History pages with tree views for Orders and Invoices
    """,
    "author": "Sayed Hassan",
    "website": "",
    "license": "LGPL-3",
    "version": "17.0.1.0.0",
    "depends": ["base", "contacts", "sale", "account"],
    "data": [
        "views/res_partner_history_view.xml",
    ],
    "installable": True,
    "application": False,
}
