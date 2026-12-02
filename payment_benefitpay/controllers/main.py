# -*- coding: utf-8 -*-
import logging
import pprint

from odoo import http
from odoo.http import request
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class BenefitPayController(http.Controller):

    # ── SDK callback: JS posts here after InApp.open() resolves ───────────────
    @http.route(
        "/payment/benefitpay/callback",
        type="json",
        auth="public",
        methods=["POST"],
        csrf=False,
        save_session=False,
    )
    def benefitpay_callback(self):
        """
        Receives the InApp.js SDK callback payload posted by the browser.

        The JS calls this for BOTH success and error events so that Odoo can
        update the transaction state via check-status API verification.

        SECURITY: No sensitive action is taken based solely on this data.
        The transaction.py model always calls _benefitpay_check_status() first.
        """
        notification_data = request.get_json_data()
        _logger.info(
            "BenefitPay callback received:\n%s",
            pprint.pformat(notification_data),
        )

        # Validate minimum required field
        reference = notification_data.get("referenceNumber")
        if not reference:
            _logger.warning("BenefitPay callback missing referenceNumber")
            return {"status": "error", "message": "Missing referenceNumber"}

        try:
            # Standard Odoo payment flow: find tx → process notification
            tx = request.env["payment.transaction"].sudo()._get_tx_from_notification_data(
                "benefitpay", notification_data
            )
            tx._process_notification_data(notification_data)
        except ValidationError as exc:
            _logger.exception("BenefitPay: validation error for ref=%s", reference)
            return {"status": "error", "message": str(exc)}
        except Exception as exc:
            _logger.exception("BenefitPay: unexpected error for ref=%s", reference)
            return {"status": "error", "message": "Internal error"}

        return {"status": "ok", "reference": reference}

    # ── Return page: browser lands here after popup closes ────────────────────
    @http.route(
        "/payment/benefitpay/return",
        type="http",
        auth="public",
        methods=["GET", "POST"],
        csrf=False,
        save_session=False,
        website=True,
    )
    def benefitpay_return(self, **kwargs):
        """
        Browser redirect target after the BenefitPay QR popup closes.
        The JS callback above already handled the actual result, so we simply
        redirect to Odoo's standard payment status page.
        """
        _logger.info("BenefitPay return | params=%s", kwargs)
        return request.redirect("/payment/status")
