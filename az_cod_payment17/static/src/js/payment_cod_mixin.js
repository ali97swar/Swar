/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { jsonrpc, RPCError } from "@web/core/network/rpc_service";
import { ConfirmationDialog } from '@web/core/confirmation_dialog/confirmation_dialog';
export default {

    /**
     * Simulate a feedback from a payment provider and redirect the customer to the status page.
     *
     * @private
     * @param {object} processingValues - The processing values of the transaction.
     * @return {void}
     */
    async processCODPayment(processingValues) {
        const customerInput = document.getElementById('customer_input').value;

//        const simulatedPaymentState = document.getElementById('simulated_payment_state').value;
        const simulatedPaymentState = 'done';
        console.log("processingValues", processingValues)
        console.log("customerInput", customerInput)

        jsonrpc('/payment/cod/cod_payment', {
            'reference': processingValues.reference,
            'payment_details': customerInput,
            'cod_simulated_state': simulatedPaymentState,
        }).then(() => {
            window.location = '/payment/status';
        }).catch(error => {
            if (error instanceof RPCError) {
                this._displayErrorDialog(_t("Payment processing failed"), error.data.message);
                this._enableButton?.(); // This method doesn't exists in Express Checkout form.
            } else {
                return Promise.reject(error);
            }
        });
    },
    _displayErrorDialog(title, errorMessage = '') {
        this.call('dialog', 'add', ConfirmationDialog, { title: title, body: errorMessage || "" });
    },

};
