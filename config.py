# config.py
from __future__ import annotations
from typing import Dict
from models import BrandSelectors

BRANDS: Dict[str, BrandSelectors] = {
    # -----------------------------
    # Example placeholder brand (for tests/reference)
    # -----------------------------
    "acme": BrandSelectors(
        # Auth (acme uses login; guest disabled)
        loginUrl="https://shop.example.test/login",
        emailInput='[data-test="login-email"]',
        passwordInput='[data-test="login-password"]',
        loginSubmitBtn='[data-test="login-submit"]',
        loginFormSelector=None,
        cookieAcceptSelector=None,

        # Product / cart
        addToCartBtn='[data-test="add-to-cart"]',
        cartUrl="https://shop.example.test/cart",
        cartLineItemSelector='[data-test="cart-item"]',
        proceedToCheckoutBtn='[data-test="proceed-checkout"]',

        # Guest checkout
        isGuestCheckout=False,
        guestEmailInput=None,
        guestContinueBtn=None,

        # Shipping
        shippingFullName='[data-test="ship-fullname"]',
        shippingLine1='[data-test="ship-line1"]',
        shippingLine2='[data-test="ship-line2"]',
        shippingCity='[data-test="ship-city"]',
        shippingState='[data-test="ship-state"]',
        shippingPostal='[data-test="ship-postal"]',
        shippingPhone='[data-test="ship-phone"]',
        shippingContinueBtn='[data-test="ship-continue"]',

        # Payment
        paymentHolder='[data-test="card-name"]',
        paymentNumber='[data-test="card-number"]',
        paymentExpMonth='[data-test="card-exp-mm"]',
        paymentExpYear='[data-test="card-exp-yy"]',
        paymentCVV='[data-test="card-cvv"]',
        paymentContinueBtn='[data-test="pay-continue"]',

        # Review
        reviewPageSelector='[data-test="review-order"]',
        placeOrderBtn='[data-test="place-order"]',

        # Detection hooks
        captchaSelector='iframe[title*="captcha"], .h-captcha, .g-recaptcha',
        otpSelector='[data-test="otp-input"], input[name="otp"]',
        rateLimitSelector='[data-test="rate-limit"], .error-429',

        # Brand behavior / PDP helpers
        defaultTimeoutMs=20000,
        productPathTemplate="/p/{sku}",
        usesIframePayment=False,
        popupCloseSelector=None,
    ),

    # -----------------------------
    # Vuori (guest checkout, Shopify-like)
    # -----------------------------
    "vuori": BrandSelectors(
        # Auth (guest flow)
        loginUrl=None,
        emailInput=None,
        passwordInput=None,
        loginSubmitBtn=None,
        loginFormSelector=None,

        # Cookie banner / promo popup close
        cookieAcceptSelector='#onetrust-accept-btn-handler, button:has-text("Accept")',
        popupCloseSelector=(
            'button[aria-label*="close" i], button[title*="close" i], '
            '.klaviyo-close-form, .needsclick, .modal__close, .Popup__Close, .close, .Close'
        ),

        # Product / cart
        addToCartBtn=(
            'button:has-text("Add to bag"), '
            'button:has-text("Add to Bag"), '
            'button:has-text("Add to cart"), '
            'button[data-testid*="add"], '
            'button[id*="add"][type="submit"]'
        ),

        cartUrl="https://vuoriclothing.com/cart",
        cartLineItemSelector='.cart__row, [data-cart-item], [data-cart-item-key]',
        proceedToCheckoutBtn='button[name="checkout"], a[href="/checkout"]',

        # Guest checkout (contact step)
        isGuestCheckout=True,
        guestEmailInput='input[name="checkout[email]"]',
        guestContinueBtn='button[type="submit"]',

        # Shipping (Shopify standard)
        shippingFullName='input[name="checkout[shipping_address][first_name]"]',
        shippingLine1='input[name="checkout[shipping_address][address1]"]',
        shippingLine2='input[name="checkout[shipping_address][address2]"]',
        shippingCity='input[name="checkout[shipping_address][city]"]',
        shippingState='select[name="checkout[shipping_address][province]"]',
        shippingPostal='input[name="checkout[shipping_address][zip]"]',
        shippingPhone='input[name="checkout[shipping_address][phone]"]',
        shippingContinueBtn='button[type="submit"]',

        # Payment (Shopify hosted fields / iframes)
        paymentHolder='input[name="checkout[credit_card][name]"]',
        paymentNumber='iframe[name="card-fields-number"]',
        paymentExpMonth='iframe[name="card-fields-expiry"]',  # combined MM/YY
        paymentExpYear='iframe[name="card-fields-expiry"]',
        paymentCVV='iframe[name="card-fields-verification_value"]',
        paymentContinueBtn='button[type="submit"]',

        # Review & place order
        reviewPageSelector='[data-step="review"], .review-block, #checkout-review',
        placeOrderBtn='button[type="submit"]',

        # Detection hooks
        captchaSelector='iframe[title*="captcha"], .h-captcha, .g-recaptcha',
        otpSelector='input[name="otp"], [data-test="otp-input"]',
        rateLimitSelector='[data-test="rate-limit"], .error-429',

        # Brand behavior / PDP helpers
        defaultTimeoutMs=25000,
        productPathTemplate="/products/{sku}",
        usesIframePayment=True,
        sizeContainerSelector=None,
        lengthContainerSelector=None,
        # (optional labels; helpful if the site adds grouped legends later)
        variantSizeLabel="Size",
        variantLengthLabel="Length",
        
    ),
}


def get_brand_selectors(brand_key: str) -> BrandSelectors:
    try:
        return BRANDS[brand_key]
    except KeyError:
        raise SystemExit(f"[FATAL] Unknown brand '{brand_key}'. Available: {', '.join(BRANDS.keys())}")
