# payment_benefitpay

**Odoo 17 Payment Provider – FOO BenefitPay Web Checkout SDK**

---

## Module Structure

```
payment_benefitpay/
├── __manifest__.py
├── __init__.py
├── controllers/
│   ├── __init__.py
│   └── main.py                    ← /payment/benefitpay/callback + /return
├── models/
│   ├── __init__.py
│   ├── payment_provider.py        ← credentials, signing, check-status API
│   └── payment_transaction.py    ← _process_notification_data, error codes
├── views/
│   ├── payment_benefitpay_templates.xml   ← QWeb checkout form + status page
│   └── payment_provider_views.xml         ← backend settings form tab
├── data/
│   └── payment_provider_data.xml          ← default provider record
├── security/
│   └── ir.model.access.csv
└── static/
    └── src/
        ├── js/
        │   └── payment_benefitpay.js      ← InApp.open() wiring
        └── libs/
            └── InApp.min.js               ← ← ← PUT SDK FILE HERE
```

---

## Installation

### Step 1 – Add the SDK file

Download `InApp.min.js` from the FOO/BenefitPay merchant portal and place it at:

```
payment_benefitpay/static/src/libs/InApp.min.js
```

Then add it to `__manifest__.py` assets:

```python
'assets': {
    'web.assets_frontend': [
        'payment_benefitpay/static/src/libs/InApp.min.js',   # ← add this line
        'payment_benefitpay/static/src/js/payment_benefitpay.js',
    ],
},
```

### Step 2 – Copy module to Odoo addons path

```bash
cp -r payment_benefitpay /path/to/odoo/addons/
# or your custom addons path
```

### Step 3 – Install in Odoo

```bash
# Restart Odoo with update flag
./odoo-bin -d your_database -u payment_benefitpay
```

Or via the UI: **Apps → search "BenefitPay" → Install**

### Step 4 – Configure credentials

Go to **Accounting → Configuration → Payment Providers → BenefitPay**

Fill in the **BenefitPay** tab:

| Field | Value |
|-------|-------|
| Merchant ID | From FOO portal |
| App ID | From FOO portal |
| Secret Key | From FOO portal (never share) |
| X-CLIENT-ID | From FOO portal |
| QR Timeout | 150000 (ms) = 2.5 min |
| Show Result | Show payment result in app |
| Mobile QR | Show QR on mobile |

Set **Provider State**:
- `Test` → uses `https://benefit-checkout.test-benefitpay.bh`
- `Enabled` → uses `https://benefit-checkout.benefitpay.bh`

### Step 5 – Set currency

Ensure your **BHD journal** is configured. BenefitPay will reject any non-BHD currency at the constraint level.

---

## How It Works

```
Customer clicks Pay
        │
        ▼
InApp.open(signed_params)          ← FOO SDK, QR popup appears
        │
        ├── Customer scans QR in BenefitPay app
        │
        ▼
SDK fires successCb / errorCb
        │
        ▼
POST /payment/benefitpay/callback  ← Odoo JSON route (controllers/main.py)
        │
        ▼
_process_notification_data()       ← models/payment_transaction.py
        │
        ▼
_benefitpay_check_status()         ← POST to FOO check-status API
        │                             signed with HMAC-SHA256 (KEYVAL)
        ├── status == "success" → tx._set_done()
        └── status == "failed"  → tx._set_error("BEN-51: Insufficient funds")
        │
        ▼
Redirect → /payment/status         ← standard Odoo confirmation page
```

> **Critical:** Per FOO spec §1.2.2 — "Successful operation does NOT indicate
> successful payment." The check-status call is **mandatory** before marking
> any transaction as paid.

---

## Webhook (optional)

If FOO sends async status pushes to your server, configure the webhook URL
in the FOO merchant portal:

```
https://yourodoo.com/payment/benefitpay/callback
```

The same controller handles both browser callbacks and server webhooks.
