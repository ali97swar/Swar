
document.addEventListener('DOMContentLoaded', function () {
    const checkoutScriptUrl = 'https://afs.gateway.mastercard.com/static/checkout/checkout.min.js';

    function loadCheckoutScript(callback) {
        const script = document.createElement('script');
        script.src = checkoutScriptUrl;
        script.onload = callback;
        script.onerror = function () {
            console.error('Failed to load the Checkout script.');
        };
        document.head.appendChild(script);
    }
    // call Checkout to get payment page
    function initializeCheckout() {
        const checkoutVersion = '69';
        const checkoutJsUrl = 'https://afs.gateway.mastercard.com/checkout/version/${checkoutVersion}/checkout.js';

        const dataDiv = document.getElementById('show_checkout_payment_page_div');
        if (dataDiv){
            const data = {
                session_id: dataDiv.getAttribute('data-session-id'),
                provider: dataDiv.getAttribute('data-provider'),
                result: dataDiv.getAttribute('data-result'),
                error: {
                    explanation: dataDiv.getAttribute('data-error-explanation')
                }
            };

            if (data.provider === 'afs') {
                if (data.result !== 'ERROR') {
                    Checkout.configure({
                        session: {
                            id: data.session_id,
                        },
                    });
                    Checkout.showPaymentPage();
                } else {
                    const errorMsg = data.error.explanation;
                    alert(errorMsg);
                }
           }
        }
    }

    loadCheckoutScript(initializeCheckout);
});
