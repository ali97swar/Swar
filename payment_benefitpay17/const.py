
SUPPORTED_CURRENCIES = [
    'BHD',
]

# Mapping of transaction states to Flutterwave payment statuses.
PAYMENT_STATUS_MAPPING = {
    'pending': ['pending auth'],
    'done': ['successful'],
    'cancel': ['cancelled'],
    'error': ['failed'],
}

# The codes of the payment methods to activate when Flutterwave is activated.
DEFAULT_PAYMENT_METHODS_CODES = [
    'benefitpay',
    # # Primary payment methods.
    # 'card',
    # 'mpesa',
    # # Brand payment methods.
    # 'visa',
    # 'mastercard',
    # 'amex',
    # 'discover',
]

PAYMENT_METHODS_MAPPING = {
    'benefitpay': 'benefitpay',
}
