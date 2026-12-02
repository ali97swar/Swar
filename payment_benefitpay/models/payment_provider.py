# -*- coding: utf-8 -*-
import base64
import hashlib
import hmac as _hmac
import logging
import uuid

import requests
from werkzeug import urls

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

# ── Params excluded from HMAC canonical string (FOO spec §1.2.2 / §2.1.3) ────
_HASH_EXCLUDE = frozenset({"lang", "hashedString"})

# ── Endpoints ─────────────────────────────────────────────────────────────────
_ENDPOINT_SANDBOX    = "https://benefit-checkout.test-benefitpay.bh"
_ENDPOINT_PRODUCTION = "https://benefit-checkout.benefitpay.bh"

# Check-status API uses a different subdomain from the SDK checkout endpoint
_API_SANDBOX    = "https://api.test-benefitpay.bh"
_API_PRODUCTION = "https://api.benefitpay.bh"


# ─────────────────────────────────────────────────────────────────────────────
#  HMAC helpers
# ─────────────────────────────────────────────────────────────────────────────

def _build_canonical(params: dict) -> str:
    """
    Sort params ascending by key, skip excluded keys, format as:
        key="value",key="value",...
    Per FOO spec §2.1.3 (KEYVAL algorithm).
    """
    pairs = sorted(
        ((k, str(v)) for k, v in params.items() if k not in _HASH_EXCLUDE),
        key=lambda kv: kv[0],
    )
    return ",".join(f'{k}="{v}"' for k, v in pairs)


def _sign(params: dict, secret: str) -> str:
    """
    base64( hmac_sha256(secret_key, canonical_string) )
    Header name: X-FOO-Signature
    Header type: X-FOO-Signature-Type: KEYVAL
    """
    canonical = _build_canonical(params)
    raw = _hmac.new(
        secret.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return base64.b64encode(raw).decode("utf-8")


# ─────────────────────────────────────────────────────────────────────────────
#  payment.provider extension
# ─────────────────────────────────────────────────────────────────────────────

class PaymentProviderBenefitPay(models.Model):
    _inherit = "payment.provider"

    # ── Provider code ─────────────────────────────────────────────────────────
    code = fields.Selection(
        selection_add=[("benefitpay", "BenefitPay")],
        ondelete={"benefitpay": "set default"},
    )

    # ── Credentials (system-only, not visible to portal users) ───────────────
    benefitpay_merchant_id = fields.Char(
        string="Merchant ID",
        required_if_provider="benefitpay",
        groups="base.group_system",
        help="Merchant ID provided by FOO / BenefitPay portal.",
    )
    benefitpay_app_id = fields.Char(
        string="App ID",
        required_if_provider="benefitpay",
        groups="base.group_system",
        help="App ID provided by FOO / BenefitPay portal.",
    )
    benefitpay_secret_key = fields.Char(
        string="Secret Key",
        required_if_provider="benefitpay",
        groups="base.group_system",
        help="HMAC secret key – NEVER expose client-side.",
    )
    benefitpay_client_id = fields.Char(
        string="X-CLIENT-ID",
        required_if_provider="benefitpay",
        groups="base.group_system",
        help="Client ID sent in X-CLIENT-ID header for the check-status API.",
    )

    # ── UI / behaviour options ────────────────────────────────────────────────
    benefitpay_qr_timeout = fields.Integer(
        string="QR Timeout (ms)",
        default=150000,
        help="Milliseconds before the QR popup auto-closes (spec default: 150000 = 2.5 min).",
    )
    benefitpay_show_result = fields.Selection(
        selection=[
            ("1", "Show payment result in BenefitPay app"),
            ("0", "Show 'Check merchant website' message"),
        ],
        string="Show Result in App",
        default="1",
    )
    benefitpay_hide_mobile_qr = fields.Selection(
        selection=[
            ("0", "Show QR code on mobile"),
            ("1", "Hide QR code on mobile"),
        ],
        string="Mobile QR Code",
        default="0",
    )

    # ── Computed endpoint (sandbox vs production) ─────────────────────────────
    benefitpay_endpoint = fields.Char(
        string="SDK Endpoint",
        compute="_compute_benefitpay_endpoint",
        store=False,
    )
    benefitpay_api_url = fields.Char(
        string="API Base URL",
        compute="_compute_benefitpay_endpoint",
        store=False,
    )

    @api.depends("state")
    def _compute_benefitpay_endpoint(self):
        for rec in self:
            rec.benefitpay_endpoint = (
                _ENDPOINT_SANDBOX if rec.state == "test" else _ENDPOINT_PRODUCTION
            )
            rec.benefitpay_api_url = (
                _API_SANDBOX if rec.state == "test" else _API_PRODUCTION
            )

    # ── Currency constraint: BHD only ─────────────────────────────────────────
    @api.constrains("currency_ids")
    def _check_benefitpay_currency(self):
        for rec in self.filtered(lambda p: p.code == "benefitpay"):
            if any(c.name != "BHD" for c in rec.currency_ids):
                raise ValidationError(
                    _("BenefitPay only supports Bahraini Dinar (BHD). "
                      "Please remove any other currencies.")
                )

    # ─────────────────────────────────────────────────────────────────────────
    #  Odoo payment flow overrides
    # ─────────────────────────────────────────────────────────────────────────

    def _get_supported_currencies(self):
        """Restrict the currency dropdown to BHD only on the checkout page."""
        supported = super()._get_supported_currencies()
        if self.code == "benefitpay":
            return supported.filtered(lambda c: c.name == "BHD")
        return supported

    def _get_specific_rendering_values(self, processing_values):
        """
        Build the signed payload dict that the QWeb template passes into
        InApp.open().

        Called by payment.transaction._get_processing_values() during checkout.
        The returned dict is available as `rendering_values` in the template.
        """
        self.ensure_one()
        if self.code != "benefitpay":
            return super()._get_specific_rendering_values(processing_values)

        reference = processing_values.get("reference", "")
        amount    = processing_values["amount"]
        currency  = "BHD"   # REQUIREMENT: always BHD, never trust the caller

        # Build and sign the payload
        params_to_sign = {
            "appId":               self.benefitpay_app_id,
            "merchantId":          self.benefitpay_merchant_id,
            "referenceNumber":     reference,
            "transactionAmount":   f"{amount:.3f}",
            "transactionCurrency": currency,
        }
        secure_hash = _sign(params_to_sign, self.benefitpay_secret_key)

        # Build the absolute callback URL for the JS to post back to Odoo
        base_url = self.env["ir.config_parameter"].sudo().get_param("web.base.url")
        callback_url = urls.url_join(base_url, "/payment/benefitpay/callback")
        return_url   = urls.url_join(base_url, "/payment/benefitpay/return")

        return {
            # SDK params
            "api_url":              self.benefitpay_endpoint,
            "merchant_id":          self.benefitpay_merchant_id,
            "app_id":               self.benefitpay_app_id,
            "reference_number":     reference,
            "transaction_amount":   f"{amount:.3f}",
            "transaction_currency": currency,
            "hashed_string":        secure_hash,   # legacy passthrough field
            "secure_hash":          secure_hash,
            "show_result":          self.benefitpay_show_result,
            "hide_mobile_qr":       self.benefitpay_hide_mobile_qr,
            "qr_timeout":           self.benefitpay_qr_timeout,
            # Odoo URLs for JS callbacks
            "callback_url":         callback_url,
            "return_url":           return_url,
        }

    # ─────────────────────────────────────────────────────────────────────────
    #  Check-status API proxy (called from payment.transaction)
    # ─────────────────────────────────────────────────────────────────────────

    def _benefitpay_check_status(self, reference: str) -> dict:
        """
        Call FOO check-status API (spec §2.2.2).

        CRITICAL: Per spec §1.2.2:
            'Successful operation does NOT indicate successful payment.
             IT IS REQUIRED to use Payment Transaction Status API to check
             if the payment is successful or not.'

        Always call this before marking a transaction as paid.
        Returns the full JSON response dict from the gateway.
        """
        self.ensure_one()

        # Derive the API base URL directly from state — avoids computed field
        # being empty in sudo/background contexts (store=False fields can be
        # unreliable when called outside a normal request environment).
        api_base  = _API_SANDBOX if self.state == "test" else _API_PRODUCTION
        check_url = f"{api_base}/web/v1/merchant/transaction/check-status"

        _logger.info("BenefitPay check-status URL: %s | ref=%s", check_url, reference)

        params_to_sign = {
            "merchant_id":  self.benefitpay_merchant_id,
            "reference_id": reference,
        }
        signature = _sign(params_to_sign, self.benefitpay_secret_key)

        headers = {
            "Content-Type":         "application/json",
            "X-FOO-Signature":      signature,
            "X-FOO-Signature-Type": "KEYVAL",
            "X-CLIENT-ID":          self.benefitpay_client_id or "",
        }
        body = {
            "merchant_id":  self.benefitpay_merchant_id,
            "reference_id": reference,
        }

        try:
            resp = requests.post(check_url, json=body, headers=headers, timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as exc:
            _logger.error("BenefitPay check-status request failed: %s", exc)
            raise ValidationError(
                _("BenefitPay: could not reach payment gateway to verify status. "
                  "Please try again or contact support.")
            )

        _logger.info(
            "BenefitPay check-status | ref=%s  meta=%s  status=%s",
            reference,
            data.get("meta", {}).get("status"),
            data.get("response", {}).get("status"),
        )
        return data
