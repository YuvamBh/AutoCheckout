from __future__ import annotations
from typing import Optional, List, Literal
from pydantic import BaseModel, Field, EmailStr, validator


class ShippingAddress(BaseModel):
    fullName: str = Field(..., min_length=1)
    line1: str = Field(..., min_length=1)
    line2: Optional[str] = Field(default=None)
    city: str = Field(..., min_length=1)
    state: str = Field(..., min_length=2, max_length=2, description="US state code (e.g., AZ)")
    postalCode: str = Field(..., pattern=r"^\d{5}(-\d{4})?$")
    country: Literal["US"] = "US"
    phone: str = Field(..., min_length=7, max_length=20)

    @validator("phone", allow_reuse=True)
    def normalize_phone(cls, v: str) -> str:
        # Keep digits and +; remove formatting
        digits = "".join(ch for ch in v if ch.isdigit() or ch == "+")
        return digits


class PaymentCard(BaseModel):
    holderName: str = Field(..., min_length=1)
    number: str = Field(..., pattern=r"^\d{12,19}$", description="12–19 digits per ISO/PCI BIN ranges")
    expMonth: str = Field(..., pattern=r"^(0[1-9]|1[0-2])$")
    expYear: str = Field(..., pattern=r"^\d{2}$", description="YY format expected by most forms")
    cvv: str = Field(..., pattern=r"^\d{3,4}$")

    @property
    def masked_number(self) -> str:
        return f"{'*' * (len(self.number)-4)}{self.number[-4:]}"


class ProductLine(BaseModel):
    sku: str = Field(..., min_length=1)
    quantity: int = Field(1, ge=1)


class UserSettings(BaseModel):
    headless: bool = True
    waitTimeMs: int = Field(800, ge=0, description="Default per-step small wait in ms")
    autoSubmit: bool = Field(False, description="False => dry-run; stop before final submit")


class UserData(BaseModel):
    email: EmailStr
    # Optional to support email-only/guest flows
    password: Optional[str] = Field(default=None, min_length=6)
    shipping: ShippingAddress
    payment: PaymentCard
    cart: List[ProductLine]
    settings: UserSettings
    preferences: Optional[Preferences] = None

    @validator("email", allow_reuse=True)
    def lower_email(cls, v: str) -> str:
        return v.lower()

class Preferences(BaseModel):
    preferredSize: Optional[str] = None
    fallbackSize: Optional[str] = None
    preferredLength: Optional[str] = None
    fallbackLength: Optional[str] = None

class BrandSelectors(BaseModel):
    # ===== Authentication (optional for guest flows) =====
    loginUrl: Optional[str] = None
    emailInput: Optional[str] = None
    passwordInput: Optional[str] = None
    loginSubmitBtn: Optional[str] = None
    # Scoped form + cookie banner
    loginFormSelector: Optional[str] = None
    cookieAcceptSelector: Optional[str] = None
    popupCloseSelector: Optional[str] = None
    sizeContainerSelector: Optional[str] = None
    lengthContainerSelector: Optional[str] = None

    # ===== Product & Cart =====
    searchInput: Optional[str] = None
    addToCartBtn: str
    cartUrl: str
    cartLineItemSelector: str
    proceedToCheckoutBtn: str

    # ===== Guest checkout (contact step) =====
    isGuestCheckout: bool = True
    guestEmailInput: Optional[str] = None
    guestContinueBtn: Optional[str] = None

    # ===== Shipping =====
    # NOTE: For Shopify, shippingFullName typically maps to first_name.
    shippingFullName: str
    shippingLine1: str
    shippingLine2: Optional[str] = None
    shippingCity: str
    shippingState: str
    shippingPostal: str
    shippingPhone: str
    shippingContinueBtn: str

    # ===== Payment =====
    # For hosted fields, holder may be absent/autofilled.
    paymentHolder: Optional[str] = None
    paymentNumber: str
    paymentExpMonth: str
    paymentExpYear: str
    paymentCVV: str
    paymentContinueBtn: str

    # ===== Review & Place Order =====
    reviewPageSelector: str
    placeOrderBtn: str

    # ===== Detection hooks =====
    captchaSelector: Optional[str] = None
    otpSelector: Optional[str] = None
    rateLimitSelector: Optional[str] = None

    # ===== Brand behaviors / misc =====
    defaultTimeoutMs: int = 20000
    productPathTemplate: str = "/p/{sku}"
    usesIframePayment: bool = False
    
# models.py (add this new model near the top with the others)
class Preferences(BaseModel):
    preferredSize: Optional[str] = None
    fallbackSize: Optional[str] = None

