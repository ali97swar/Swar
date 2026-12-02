# -*- coding: utf-8 -*-
import logging
import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

# ── BenefitPay (BEN-xx) error codes (spec §2.2.3) ────────────────────────────
_BEN_ERRORS = {
    "BEN-00": "Generic error",
    "BEN-04": "Pick-up card",
    "BEN-05": "Please contact your issuer bank",
    "BEN-12": "Invalid transaction",
    "BEN-14": "Invalid card – please delete and re-add your card",
    "BEN-33": "Expired card – please delete and re-add your card",
    "BEN-36": "Restricted card – please delete and re-add your card",
    "BEN-38": "Allowable PIN tries exceeded",
    "BEN-51": "Insufficient funds",
    "BEN-54": "Expired card – please delete and re-add your card",
    "BEN-55": "Incorrect PIN",
    "BEN-61": "Daily transaction limit exceeded",
    "BEN-62": "Restricted card",
    "BEN-65": "Exceeds withdrawal frequency limit",
    "BEN-67": "Restricted card",
    "BEN-75": "Allowable number of PIN tries exceeded",
    "BEN-76": "Ineligible card – please delete and re-add your card",
    "BEN-78": "Please delete and re-add your card, or contact your bank",
    "BEN-88": "BENEFIT PGW system error",
    "BEN-91": "Issuer is inoperative",
    "BEN-95": "Payment requires OTP verification",
    "IPAY0100400": "Invalid OTP entered",
    "OTP EXPIRED": "OTP has expired – please restart the payment",
}

# ── MPGS (FOO-xxx) error codes (spec §2.2.4) ──────────────────────────────────
_MPGS_ERRORS = {
    "PAY-400": "Bad request",
    "FOO-200": "Success",
    "FOO-204": "Expired card",
    "FOO-205": "Insufficient funds",
    "FOO-215": "Card is not authenticated",
    "FOO-217": "Acquirer system error occurred",
    "FOO-218": "Transaction approved – pending batch settlement",
    "FOO-219": "Card not enrolled in 3D Secure",
    "FOO-231": "PIN entry tries exceeded",
    "FOO-232": "Cancelled",
    "FOO-235": "Gateway system fault",
    "FOO-236": "Timed out",
    "FOO-241": "Transaction created – awaiting acquirer response",
    "FOO-248": "Operation not permitted",
    "FOO-254": "CVV verification failed",
    "FOO-263": "PIN verification failed",
    "FOO-264": "Deferred transaction – awaiting processing",
    "FOO-265": "Declined – address verification failure",
    "FOO-267": "Declined – address and CVV verification failure",
    "FOO-269": "Blocked by risk or 3D Secure rules",
    "FOO-270": "Declined – do not contact issuer",
    "FOO-271": "Declined – payment plan issue",
    "FOO-272": "Declined – duplicate batch",
    "FOO-273": "Order locked – another transaction in progress",
    "FOO-274": "Transaction pending",
    "FOO-275": "Gateway could not determine payment outcome",
    "FOO-277": "Transaction declined by issuer",
}

# ── FOO platform codes (spec §2.2.1) ─────────────────────────────────────────
_FOO_STATUS = {
    "FOO_001": "Terminal has been blocked",
    "FOO_002": "Reference number already used",
    "FOO_003": "Merchant does not support this payment type",
    "FOO_004": "Invalid merchant",
    "FOO_005": "App not available",
    "FOO_006": "Outdated app",
    "FOO_007": "Merchant not configured for Masterpass",
    "FOO_008": "Payment gateway not configured for this payment type",
    "FOO_009": "Invalid QR string",
    "FOO_010": "Invalid hash string",
    "FOO_011": "Merchant is inactive",
    "FOO_012": "Invalid code",
    "FOO_013": "Invoice not available",
    "FOO_300": "Unauthorised",
    "FOO_301": "Invalid app",
}


def _friendly_error(error_code, error_description=""):
    return (
        _BEN_ERRORS.get(error_code)
        or _MPGS_ERRORS.get(error_code)
        or _FOO_STATUS.get(error_code)
        or error_description
        or "Payment was declined. Please try a different payment method."
    )


class PaymentTransactionBenefitPay(models.Model):
    _inherit = "payment.transaction"

    # ── Processing values → JS ────────────────────────────────────────────────

    def _get_specific_processing_values(self, processing_values):
        res = super()._get_specific_processing_values(processing_values)
        if self.provider_code != "benefitpay":
            return res

        provider  = self.provider_id
        amount    = self.amount
        currency  = "BHD"

        # Strip non-alphanumeric chars — BenefitPay rejects slashes in referenceNumber
        reference = re.sub(r'[^A-Za-z0-9]', '', self.reference)

        # Store sanitized ref immediately so poll/callback lookups work
        self.sudo().write({"provider_reference": reference})

        params_to_sign = {
            "appId":               provider.benefitpay_app_id,
            "merchantId":          provider.benefitpay_merchant_id,
            "referenceNumber":     reference,
            "transactionAmount":   f"{amount:.3f}",
            "transactionCurrency": currency,
        }
        from .payment_provider import _sign
        secure_hash = _sign(params_to_sign, provider.benefitpay_secret_key)

        return {
            "merchant_id":          provider.benefitpay_merchant_id,
            "app_id":               provider.benefitpay_app_id,
            "reference_number":     reference,
            "transaction_amount":   f"{amount:.3f}",
            "transaction_currency": currency,
            "hashed_string":        secure_hash,
            "secure_hash":          secure_hash,
            "show_result":          provider.benefitpay_show_result,
            "hide_mobile_qr":       provider.benefitpay_hide_mobile_qr,
            "qr_timeout":           provider.benefitpay_qr_timeout,
            "api_url":              provider.benefitpay_endpoint,
        }

    def _get_specific_secret_keys(self):
        keys = super()._get_specific_secret_keys()
        if self.provider_code == "benefitpay":
            return {*keys, "secure_hash", "hashed_string"}
        return keys

    # ── Notification / callback lookup ────────────────────────────────────────

    def _get_tx_from_notification_data(self, provider_code, notification_data):
        tx = super()._get_tx_from_notification_data(provider_code, notification_data)
        if provider_code != "benefitpay" or len(tx) == 1:
            return tx

        reference = notification_data.get("referenceNumber")
        if not reference:
            raise ValidationError(
                _("BenefitPay: missing referenceNumber in notification data")
            )
        tx = self.search([
            ("provider_reference", "=", reference),
            ("provider_code", "=", "benefitpay"),
        ])
        if not tx:
            tx = self.search([
                ("reference", "=", reference),
                ("provider_code", "=", "benefitpay"),
            ])
        if not tx:
            raise ValidationError(
                _("BenefitPay: no transaction found for reference %s") % reference
            )
        return tx

    def _process_notification_data(self, notification_data):
        if self.provider_code != "benefitpay":
            return super()._process_notification_data(notification_data)

        benefitpay_ref = self.provider_reference or re.sub(
            r'[^A-Za-z0-9]', '', self.reference
        )
        self._benefitpay_apply_status(benefitpay_ref)

    # ── Status page polling ───────────────────────────────────────────────────

    def _get_post_processing_values(self):
        """
        Called by /payment/status/poll on every polling cycle.
        While tx is pending, call check-status and update state immediately.
        The poll loop will then see state='done' and redirect the user.
        """
        if self.provider_code == "benefitpay" and self.state == "pending":
            benefitpay_ref = self.provider_reference or re.sub(
                r'[^A-Za-z0-9]', '', self.reference
            )
            if benefitpay_ref:
                try:
                    self._benefitpay_apply_status(benefitpay_ref)
                except Exception:
                    _logger.warning(
                        "BenefitPay: poll check-status failed for ref=%s",
                        benefitpay_ref, exc_info=True,
                    )
        return super()._get_post_processing_values()

    # ── Core: call check-status and apply result ──────────────────────────────

    def _benefitpay_apply_status(self, benefitpay_ref):
        """
        Call the FOO check-status API and apply the result to this transaction.
        Handles success → _set_done() + chatter message + SO confirmation.
        Handles failed  → _set_error() + chatter message.
        Handles pending (transaction not found yet) → no state change, retry next poll.
        """
        try:
            status_data = self.provider_id._benefitpay_check_status(benefitpay_ref)
        except Exception as exc:
            _logger.exception(
                "BenefitPay check-status request failed | ref=%s", benefitpay_ref
            )
            raise ValidationError(str(exc))

        meta     = status_data.get("meta", {})
        response = status_data.get("response", {})

        # Transaction not yet found on gateway — payment still in progress
        if meta.get("status") != "OK":
            msg = response.get("message", "")
            _logger.info(
                "BenefitPay: ref=%s not yet on gateway (%s) — will retry",
                benefitpay_ref, msg,
            )
            return   # stay pending; poll will retry

        gw_status  = response.get("status", "").lower()
        auth_code  = response.get("authorization_code", "")
        card_num   = response.get("card_number", "")
        gateway    = response.get("gateway", "")
        amount     = response.get("amount", "")
        error_code = response.get("error_code", "")
        error_desc = response.get("error_description", "")

        _logger.info(
            "BenefitPay check-status | ref=%s  status=%s  auth=%s",
            benefitpay_ref, gw_status, auth_code,
        )

        if gw_status == "success":
            # Update provider_reference to the real authorization code
            self.sudo().write({"provider_reference": auth_code or benefitpay_ref})

            # Mark transaction done — triggers Odoo's standard post-processing
            # (confirms sale order, registers payment on invoice, etc.)
            self._set_done()

            # Post success message on the linked sale order / invoice chatter
            self._benefitpay_post_success_message(
                auth_code=auth_code,
                card_number=card_num,
                gateway=gateway,
                amount=amount,
            )

        elif gw_status == "failed":
            friendly = _friendly_error(error_code, error_desc)
            self._set_error(
                _("BenefitPay payment failed: %s [%s]") % (friendly, error_code or "N/A")
            )
            self._benefitpay_post_failure_message(
                error_code=error_code,
                error_desc=error_desc,
                friendly=friendly,
            )
        else:
            # Unknown status — stay pending, retry next poll
            _logger.warning(
                "BenefitPay: unrecognised status '%s' for ref=%s",
                gw_status, benefitpay_ref,
            )

    # ── Chatter messages ──────────────────────────────────────────────────────

    def _benefitpay_post_success_message(self, auth_code="", card_number="",
                                          gateway="", amount=""):
        """Post a success chatter message on the linked document (SO / invoice)."""
        msg = _(
            "<b>✅ BenefitPay Payment Received</b><br/>"
            "Amount: <b>%(amount)s BHD</b><br/>"
            "Authorization Code: <b>%(auth)s</b><br/>"
            "Card: %(card)s<br/>"
            "Gateway: %(gateway)s<br/>"
            "Reference: %(ref)s",
            amount=amount or f"{self.amount:.3f}",
            auth=auth_code or "—",
            card=card_number or "—",
            gateway=gateway or "BenefitPay",
            ref=self.reference,
        )
        self._log_message_on_linked_documents(msg)

    def _benefitpay_post_failure_message(self, error_code="", error_desc="", friendly=""):
        """Post a failure chatter message on the linked document."""
        msg = _(
            "<b>❌ BenefitPay Payment Failed</b><br/>"
            "Reference: %(ref)s<br/>"
            "Error: %(friendly)s<br/>"
            "Code: %(code)s<br/>"
            "Detail: %(desc)s",
            ref=self.reference,
            friendly=friendly,
            code=error_code or "—",
            desc=error_desc or "—",
        )
        self._log_message_on_linked_documents(msg)

    def _log_message_on_linked_documents(self, msg):
        """
        Post a chatter message on every document linked to this transaction:
        sale orders, invoices, subscriptions, etc.
        Odoo stores these as payment.transaction source_transaction_id or
        via _reconcile_after_done() linking. We use the standard _get_invoices()
        and _get_source_document() helpers where available.
        """
        self.ensure_one()

        # Post on linked invoices
        try:
            invoices = self._get_invoices()
            for inv in invoices:
                inv.sudo().message_post(body=msg, message_type="comment")
        except Exception:
            pass

        # Post on linked sale orders (via invoice origin or sale_order_ids)
        try:
            sale_orders = self.sudo().sale_order_ids
            for so in sale_orders:
                so.message_post(body=msg, message_type="comment")
        except Exception:
            pass

        # Always post on the transaction itself
        try:
            self.sudo().message_post(body=msg, message_type="comment")
        except Exception:
            pass
