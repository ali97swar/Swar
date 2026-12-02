/** @odoo-module **/
/**
 * payment_benefitpay/static/src/js/payment_benefitpay.js
 *
 * How payment confirmation works (no JS callback needed):
 * -------------------------------------------------------
 * 1. User clicks Pay → Odoo creates payment.transaction (state=pending).
 * 2. _processDirectFlow() calls InApp.open() with signed params.
 * 3. User scans QR in TBenefitPay app and approves.
 * 4. SDK fires success/error callback → we redirect to /payment/status.
 * 5. /payment/status page polls /payment/status/poll every few seconds.
 * 6. Each poll calls _get_post_processing_values() on the server.
 * 7. Our override calls _benefitpay_check_status() on every poll while pending.
 * 8. When BenefitPay confirms success → _set_done() → poll sees state=done → redirect.
 *
 * This approach is robust: even if the SDK callback fires before the payment
 * is confirmed server-side, the polling loop catches it automatically.
 */

import paymentForm from '@payment/js/payment_form';

paymentForm.include({

    /**
     * @override
     * Tell Odoo this is a "direct" (inline) flow, not a redirect.
     * Without this, Odoo calls _processRedirectFlow which fails with null error.
     */
    async _prepareInlineForm(providerId, providerCode, paymentOptionId, paymentMethodCode, flow) {
        if (providerCode !== 'benefitpay') {
            this._super(...arguments);
            return;
        }
        if (flow === 'token') {
            return;
        }
        this._setPaymentFlow('direct');
    },

    /**
     * @override
     * Open the BenefitPay QR popup. On any resolution (success/error/close),
     * redirect to /payment/status which polls the server until state is final.
     */
    async _processDirectFlow(providerCode, paymentOptionId, paymentMethodCode, processingValues) {
        if (providerCode !== 'benefitpay') {
            this._super(...arguments);
            return;
        }

        if (typeof InApp === 'undefined') {
            this._displayErrorDialog(
                'BenefitPay unavailable',
                'The BenefitPay SDK could not be loaded. Please refresh the page and try again.'
            );
            this._enableButton?.();
            return;
        }

        InApp.open(
            /* 1st — signed SDK params (spec §1.2.2) */
            {
                merchantId:          processingValues.merchant_id,
                appId:               processingValues.app_id,
                transactionAmount:   processingValues.transaction_amount,
                transactionCurrency: processingValues.transaction_currency,
                referenceNumber:     processingValues.reference_number,
                hashedString:        processingValues.hashed_string,
                secure_hash:         processingValues.secure_hash,
                showResult:          parseInt(processingValues.show_result, 10),
                hideMobileQR:        parseInt(processingValues.hide_mobile_qr, 10),
                qr_timeout:          processingValues.qr_timeout,
            },

            /* 2nd — success: redirect to status page; polling confirms capture */
            (_data) => {
                window.location = '/payment/status';
            },

            /* 3rd — error: same redirect; polling will detect failed state */
            (_data) => {
                window.location = '/payment/status';
            },

            /* 4th — close: re-enable Pay button so user can retry */
            (_event) => {
                this._enableButton?.();
            }
        );
    },

});
