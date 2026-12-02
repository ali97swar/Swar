/** @odoo-module */

import publicWidget from '@web/legacy/js/public/public_widget';
import { jsonrpc } from "@web/core/network/rpc_service";
import { debounce } from '@web/core/utils/timing';

import { paymentExpressCheckoutForm } from '@payment/js/express_checkout_form';
import paymentCODMixin from '@az_cod_payment17/js/payment_cod_mixin';

paymentExpressCheckoutForm.include({
    events: Object.assign({}, publicWidget.Widget.prototype.events, {
        'click button[name="o_payment_submit_button"]': '_initiateExpressPayment',
    }),

    // #=== WIDGET LIFECYCLE ===#

    /**
     * @override
     */
    start: async function () {
        await this._super(...arguments);
        document.querySelector('[name="o_payment_submit_button"]')?.removeAttribute('disabled');
        this._initiateExpressPayment = debounce(this._initiateExpressPayment, 500, true);
    },

    // #=== EVENT HANDLERS ===#

    /**
     * Process the payment.
     *
     * @private
     * @param {Event} ev
     * @return {void}
     */
    async _initiateExpressPayment(ev) {
        ev.stopPropagation();
        ev.preventDefault();

        const shippingInformationRequired = document.querySelector(
            '[name="o_payment_express_checkout_form"]'
        ).dataset.shippingInfoRequired;
        const providerId = ev.target.parentElement.dataset.providerId;
        let expressShippingAddress = {};
        if (shippingInformationRequired){
            const shippingInfo = document.querySelector(
                `#o_payment_cod_shipping_info_${providerId}`
            );
            expressShippingAddress =  {
                'name': shippingInfo.querySelector('#o_payment_cod_shipping_name').value,
                'email': shippingInfo.querySelector('#o_payment_cod_shipping_email').value,
                'street': shippingInfo.querySelector('#o_payment_cod_shipping_address').value,
                'street2': shippingInfo.querySelector('#o_payment_cod_shipping_address2').value,
                'country': shippingInfo.querySelector('#o_payment_cod_shipping_zip').value,
                'city': shippingInfo.querySelector('#o_payment_cod_shipping_city').value,
                'zip':shippingInfo.querySelector('#o_payment_cod_shipping_country').value
            };
        }
        await jsonrpc(
            document.querySelector(
                '[name="o_payment_express_checkout_form"]'
            ).dataset['expressCheckoutRoute'],
            {
                'shipping_address': expressShippingAddress,
                'billing_address': {
                    'name': 'Cash on Delivery User',
                    'email': 'cod@test.com',
                    'street': 'Sk. Isa bin Ali',
                    'street2': '23',
                    'country': 'BH',
                    'city':'Manama',
                    'zip':'123456'
                },
            }
        );
        const processingValues = await jsonrpc(
            this.paymentContext['transactionRoute'],
            this._prepareTransactionRouteParams(providerId),
        )
        paymentCODMixin.processCODPayment(processingValues);
    },
});
