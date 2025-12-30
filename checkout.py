from __future__ import annotations
import os
import re
import time
from typing import Optional

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError, BrowserType
from models import UserData, BrandSelectors
from utils import LOGGER, retry, mask_email, mask_phone, mask_pan, ExitCodes


class CheckoutRunner:
    def __init__(self, brand: BrandSelectors, user: UserData, base_url: str):
        self.brand = brand
        self.user = user
        self.base_url = base_url.rstrip("/")
        self.headless = user.settings.headless
        self.wait_ms = user.settings.waitTimeMs
        self.auto_submit = user.settings.autoSubmit
        self.page = None
        
    
    #common helpers
    def _short_wait(self, ms: Optional[int] = None) -> None:
        ms = ms if ms is not None else self.wait_ms
        if ms and ms > 0:
            self.page.wait_for_timeout(ms)

    def _dismiss_overlays(self) -> None:
        """Dismiss cookie banners or marketing popups. Avoid aggressive closes on checkout."""
        #accepting cookis
        sel = getattr(self.brand, "cookieAcceptSelector", None)
        if sel:
            try:
                btn = self.page.locator(sel).first
                if btn.count():
                    LOGGER.info("Dismissing cookie banner")
                    btn.click(timeout=1500)
                    self._short_wait(150)
            except Exception:
                pass

        #closing promo/marketing popups
        if self._on_checkout_page():
            return

        sel = getattr(self.brand, "popupCloseSelector", None)
        if sel:
            try:
                close_btn = self.page.locator(sel).first
                if close_btn.count():
                    LOGGER.info("Closing promo/email popup (brand selector)")
                    close_btn.click(timeout=1500)
                    self._short_wait(150)
                    return
            except Exception:
                pass

        # Gentle fallbacks (safe outside checkout)
        try:
            dialog = self.page.get_by_role("dialog").first
            if dialog and dialog.count() and dialog.is_visible():
                for name in ["Close", "Dismiss", "No thanks", "×", "✕", "X", "No Thanks"]:
                    try:
                        dialog.get_by_role("button", name=name, exact=False).first.click(timeout=900)
                        LOGGER.info("Closed dialog via role(button)")
                        self._short_wait(120)
                        return
                    except Exception:
                        continue
                try:
                    dialog.locator("button:has(svg), [role='button']:has(svg)").first.click(timeout=900)
                    LOGGER.info("Closed dialog via icon button")
                    self._short_wait(120)
                    return
                except Exception:
                    pass
        except Exception:
            pass

        try:
            self.page.keyboard.press("Escape")
            self._short_wait(100)
        except Exception:
            pass


    #detect captcha
    def _detect_blockers(self) -> Optional[int]:
        if getattr(self.brand, "captchaSelector", None) and self.page.query_selector(self.brand.captchaSelector):
            LOGGER.error("[CAPTCHA] Captcha detected; cannot proceed headlessly. Solve manually then re-run.")
            return ExitCodes.CAPTCHA
        if getattr(self.brand, "otpSelector", None) and self.page.query_selector(self.brand.otpSelector):
            LOGGER.error("[OTP] Two-step verification detected; manual input required. Aborting.")
            return ExitCodes.OTP
        if getattr(self.brand, "rateLimitSelector", None) and self.page.query_selector(self.brand.rateLimitSelector):
            LOGGER.error("[429] Rate limit element detected. Back off and try later.")
            return ExitCodes.RATELIMIT
        return None

    #detect otp
    def _wait_for_manual_otp(self) -> int | None:
        if not getattr(self.brand, "otpSelector", None) or not self.page.query_selector(self.brand.otpSelector):
            return None
        otp_wait_sec = int(os.getenv("OTP_WAIT_SEC", "180"))
        LOGGER.warning(f"[OTP] Please enter the OTP in the browser. Waiting up to {otp_wait_sec}s...")
        deadline = time.time() + otp_wait_sec
        while time.time() < deadline:
            if not self.page.query_selector(self.brand.otpSelector):
                try:
                    self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)
                except Exception:
                    pass
                LOGGER.info("[OTP] Verified. Continuing checkout.")
                return None
            self.page.wait_for_timeout(500)
        LOGGER.error("[OTP] Timed out waiting for OTP entry.")
        return ExitCodes.OTP

    # -------------------------------------------------
    # Variant selection — ONLY Size & Length (never Color)
    # Keeps selection simple and exact: click buttons by exact visible text.
    # -------------------------------------------------
    def _click_button_exact(self, text: str) -> bool:
        """Click a <button> whose accessible name/visible text exactly equals `text`."""
        if not text:
            return False
        # Prefer ARIA role with exact name
        try:
            btn = self.page.get_by_role("button", name=text, exact=True).first
            if btn and btn.count():
                btn.click(timeout=1500)
                self._short_wait(120)
                return True
        except Exception:
            pass
        # Fallback: exact visible text using regex anchors
        try:
            btn = self.page.locator(f'text=^{re.escape(text)}$').first
            if btn and btn.count():
                candidate = btn.locator("xpath=ancestor::button[1]").first
                if candidate and candidate.count():
                    candidate.click(timeout=1500)
                    self._short_wait(120)
                    return True
        except Exception:
            pass
        # Final fallback: strict CSS on button with exact text (case-sensitive)
        try:
            btn = self.page.locator(f'button:has-text("{text}")').filter(has_text=re.compile(rf"^{re.escape(text)}$")).first
            if btn and btn.count():
                btn.click(timeout=1500)
                self._short_wait(120)
                return True
        except Exception:
             pass
        return False

    def _select_size_and_length(self) -> None:
        """
        Select Size then Length by clicking button(s) with exact text.
        We DO NOT search globally for radios to avoid Color; we only click exact size tokens and length tokens.
        """
        pref = getattr(self.user, "preferences", None)
        pref_size = getattr(pref, "preferredSize", None) if pref else None
        fb_size = getattr(pref, "fallbackSize", None) if pref else None
        pref_len = getattr(pref, "preferredLength", None) if pref else None
        fb_len  = getattr(pref, "fallbackLength", None) if pref else None

        # ----- SIZE -----
        picked_size = False
        for token in [pref_size, fb_size]:
            if token and self._click_button_exact(token):
                LOGGER.info(f"Selected Size: {token}")
                picked_size = True
                break
        if not picked_size:
            LOGGER.warning("Could not confirm Size selection (check preferences or selectors).")

        # ----- LENGTH -----
        picked_len = False
        length_try = [pref_len, fb_len, "Regular", "Short", "Long"]
        seen = set()
        dedup = [x for x in length_try if x and not (x in seen or seen.add(x))]
        for token in dedup:
            if self._click_button_exact(token):
                LOGGER.info(f"Selected Length: {token}")
                picked_len = True
                break
        if not picked_len:
            LOGGER.warning("Could not confirm Length selection (may not be required on this SKU).")

    def _click_add_to_bag(self) -> None:
        """Locate and click the 'Add to bag / Add to Cart' button; wait until enabled."""
        btn = None

        # 1) brand-provided selector(s)
        try:
            btn = self.page.locator(self.brand.addToCartBtn).first
            if not btn or not btn.count():
                btn = None
        except Exception:
            btn = None

        # 2) role+name
        if not btn:
            try:
                btn = self.page.get_by_role(
                    "button", name=re.compile(r"add\s*to\s*(bag|cart)", re.I)
                ).first
                if not btn or not btn.count():
                    btn = None
            except Exception:
                btn = None

        # 3) exact text fallback
        if not btn:
            try:
                btn = self.page.locator(
                    'button:has-text("Add to bag"), button:has-text("Add to Bag"), '
                    'button:has-text("Add to Cart"), button:has-text("Add to cart")'
                ).first
                if not btn or not btn.count():
                    btn = None
            except Exception:
                btn = None

        if not btn:
            raise RuntimeError("Add to Bag/Cart button not found. Update addToCartBtn selector.")

        # Wait until enabled & visible (disabled until variants chosen)
        for _ in range(40):
            try:
                if btn.is_visible() and btn.is_enabled() and btn.get_attribute("aria-disabled") != "true" and not btn.get_attribute("disabled"):
                    break
            except Exception:
                pass
            self._short_wait(200)

        btn.click(timeout=self.brand.defaultTimeoutMs)
        self._short_wait(250)

        # Debug after click
        self._debug_after_add_to_bag()

        # If the mini-cart drawer opened, go straight via its CTA
        if self._is_mini_cart_open():
            self._click_view_bag_in_drawer()

    def _debug_after_add_to_bag(self) -> None:
        """Log state immediately after clicking Add to Bag/Cart."""
        try:
            self._short_wait(500)  # let UI settle

            # Add button state (if still around)
            btn_state = {}
            try:
                btn = self.page.get_by_role("button", name=re.compile(r"add\s*to\s*(bag|cart)", re.I)).first
                if btn and btn.count():
                    btn_state = {
                        "visible": btn.is_visible(),
                        "enabled": btn.is_enabled(),
                        "aria-disabled": btn.get_attribute("aria-disabled"),
                        "disabled": btn.get_attribute("disabled"),
                    }
            except Exception:
                pass

            # Is mini-cart drawer open?
            drawer_open = False
            try:
                if self.page.get_by_role("button", name=re.compile(r"view bag.*checkout", re.I)).first.count():
                    drawer_open = True
                else:
                    dlg = self.page.get_by_role("dialog").first
                    if dlg and dlg.count():
                        if dlg.locator(':text("My Bag"), :text("View Bag & Checkout")').first.count():
                            drawer_open = True
            except Exception:
                pass

            # Cart count badge (if the theme exposes one)
            cart_count = None
            try:
                badge = self.page.locator('[data-cart-count], .cart-count, [aria-label*="cart"]').first
                if badge and badge.count():
                    raw = (badge.inner_text() or "").strip()
                    cart_count = int(raw) if raw.isdigit() else raw
            except Exception:
                pass

            # Toast / confirmation text (best-effort)
            toast_text = None
            try:
                toast = self.page.locator(
                    ':text("Added to bag"), :text("added to your cart"), '
                    '.cart-notification, .CartNotification, .ajaxcart__note'
                ).first
                if toast and toast.count():
                    toast_text = (toast.inner_text() or "").strip()[:200]
            except Exception:
                pass

            # “View Bag & Checkout” CTA present?
            view_bag_cta = False
            try:
                vbtn = self.page.get_by_role("button", name=re.compile(r"view bag.*checkout", re.I)).first
                vlink = self.page.get_by_role("link",   name=re.compile(r"view bag.*checkout", re.I)).first
                view_bag_cta = (vbtn and vbtn.count()) or (vlink and vlink.count())
            except Exception:
                pass

            LOGGER.info(
                f"[DEBUG] after Add → drawer_open={drawer_open}, cart_count={cart_count}, "
                f"view_bag_cta={view_bag_cta}, btn_state={btn_state}, toast={toast_text!r}"
            )
        except Exception as e:
            LOGGER.warning(f"[DEBUG] after Add: exception while probing DOM: {e}")

    # --- NEW: Drawer helpers ---
    def _is_mini_cart_open(self) -> bool:
        """Detect if the mini-cart drawer is open (Vuori/Shopify pattern)."""
        try:
            if self.page.get_by_role("button", name=re.compile(r"view bag.*checkout", re.I)).first.count():
                return True
            dlg = self.page.get_by_role("dialog").first
            if dlg and dlg.count():
                if dlg.locator(':text("My Bag"), :text("View Bag & Checkout")').first.count():
                    return True
        except Exception:
            pass
        return False

    def _click_view_bag_in_drawer(self) -> bool:
        """Click the 'View Bag & Checkout' CTA inside the mini-cart drawer."""
        try:
            btn = self.page.get_by_role("button", name=re.compile(r"view bag.*checkout", re.I)).first
            if btn and btn.count():
                LOGGER.info("Clicking 'View Bag & Checkout' (button) in mini-cart drawer")
                btn.click(timeout=3000)
                self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)
                return True
        except Exception:
            pass
        try:
            link = self.page.get_by_role("link", name=re.compile(r"view bag.*checkout", re.I)).first
            if link and link.count():
                LOGGER.info("Clicking 'View Bag & Checkout' (link) in mini-cart drawer")
                link.click(timeout=3000)
                self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)
                return True
        except Exception:
            pass
        return False

    # -------------------------------------------------
    # Flow steps
    # -------------------------------------------------
    @retry("Login / Session start")
    def _login(self) -> None:
        # Guest checkout: nothing to do here
        if getattr(self.brand, "isGuestCheckout", False):
            LOGGER.info("Guest checkout enabled: skipping login.")
            return

        # (kept for brands that may need auth in future)
        if not getattr(self.brand, "loginUrl", None):
            return
        self.page.goto(self.brand.loginUrl, timeout=self.brand.defaultTimeoutMs)
        self._short_wait()
        self._dismiss_overlays()
        if getattr(self.brand, "emailInput", None):
            self.page.fill(self.brand.emailInput, self.user.email or "")
        if self.user.password and getattr(self.brand, "passwordInput", None):
            self.page.fill(self.brand.passwordInput, self.user.password)
        if getattr(self.brand, "loginSubmitBtn", None):
            self.page.locator(self.brand.loginSubmitBtn).first.click(timeout=self.brand.defaultTimeoutMs)
        self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)
        code = self._wait_for_manual_otp()
        if code:
            raise SystemExit(code)

    @retry("Continue as guest")
    def _continue_as_guest(self) -> None:
        if not getattr(self.brand, "isGuestCheckout", False):
            return
        if not (getattr(self.brand, "guestEmailInput", None) and getattr(self.brand, "guestContinueBtn", None)):
            LOGGER.info("Guest selectors not provided; skipping guest step.")
            return
        self.page.fill(self.brand.guestEmailInput, self.user.email)
        LOGGER.info(f"Continuing as guest with {mask_email(self.user.email)}")
        self.page.locator(self.brand.guestContinueBtn).first.click(timeout=self.brand.defaultTimeoutMs)
        self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)

    @retry("Add items to cart")
    def _add_items(self) -> None:
        for line in self.user.cart:
            path = self.brand.productPathTemplate.format(sku=line.sku)
            url = f"{self.base_url}{path}"
            LOGGER.info(f"Adding SKU={line.sku} qty={line.quantity} via {url}")
            self.page.goto(url, timeout=self.brand.defaultTimeoutMs)
            self._short_wait(350)
            self._dismiss_overlays()

            # Size → Length selection before enabling Add to Cart
            self._select_size_and_length()

            for _ in range(line.quantity):
                self._click_add_to_bag()

    @retry("Open cart")
    def _open_cart(self) -> None:
        # Prefer the mini-cart drawer CTA if available
        if self._is_mini_cart_open() and self._click_view_bag_in_drawer():
            pass
        else:
            self.page.goto(self.brand.cartUrl, timeout=self.brand.defaultTimeoutMs)
            self._short_wait(150)
            self._dismiss_overlays()

        # Wait for cart-like UI
        try_selectors = [
            getattr(self.brand, "cartLineItemSelector", None),
            '.cart__row, [data-cart-item], [data-cart-item-key], [data-cart-items], .cart__items',
            'button[name="checkout"]',
            'a:has-text("Checkout"), button:has-text("Checkout"), a:has-text("Continue to Checkout"), button:has-text("Continue to Checkout")',
        ]
        for sel in try_selectors:
            if not sel:
                continue
            try:
                self.page.locator(sel).first.wait_for(state="visible", timeout=self.brand.defaultTimeoutMs)
                return
            except Exception:
                continue
        raise RuntimeError("Cart not visible after navigation.")

    @retry("Proceed to checkout")
    def _proceed_checkout(self) -> None:
        candidates = [
            getattr(self.brand, "proceedToCheckoutBtn", None),
            'button[name="checkout"]',
            'button:has-text("Checkout")',
            'a:has-text("Checkout")',
            'button:has-text("Continue to Checkout")',
            'a:has-text("Continue to Checkout")',
        ]
        for sel in candidates:
            if not sel:
                continue
            try:
                el = self.page.locator(sel).first
                if el and el.count():
                    el.click(timeout=self.brand.defaultTimeoutMs)
                    self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)
                    break
            except Exception:
                continue
        self._dismiss_overlays()
    
    @retry("Continue as guest")
    def _continue_as_guest(self) -> None:
        # If we’re already on Shopify checkout, skip this step entirely.
        if self._on_checkout_page():
            LOGGER.info("Already on checkout page; skipping guest step.")
            return

        if not getattr(self.brand, "isGuestCheckout", False):
            return
        if not (getattr(self.brand, "guestEmailInput", None) and getattr(self.brand, "guestContinueBtn", None)):
            LOGGER.info("Guest selectors not provided; skipping guest step.")
            return

        # Only continue-as-guest if the field is actually visible
        field = self.page.locator(self.brand.guestEmailInput).first
        field.wait_for(state="visible", timeout=8000)
        field.fill(self.user.email)
        LOGGER.info(f"Continuing as guest with {mask_email(self.user.email)}")
        self.page.locator(self.brand.guestContinueBtn).first.click(timeout=self.brand.defaultTimeoutMs)
        self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)

        
    def _click_checkout_continue(self) -> None:
        """
        Click the visible 'Continue …' CTA on Shopify checkout.
        Tries 'Continue to shipping' -> 'Continue to delivery' -> generic 'Continue'.
        Falls back to button[name="button"] which Shopify uses inside forms.
        """
        names = [
            re.compile(r"continue\s+to\s+shipping", re.I),
            re.compile(r"continue\s+to\s+delivery", re.I),
            re.compile(r"continue\s+to\s+payment", re.I),
            re.compile(r"continue\b", re.I),
        ]
        for rx in names:
            try:
                btn = self.page.get_by_role("button", name=rx).first
                if btn and btn.count():
                    btn.scroll_into_view_if_needed(timeout=1500)
                    btn.click(timeout=self.brand.defaultTimeoutMs)
                    self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)
                    return
            except Exception:
                continue
        # Fallbacks used by some themes/forms
        candidates = [
            'button[type="submit"]',
            'button[name="button"]',
            'button:has-text("Continue")',
        ]
        for sel in candidates:
            try:
                el = self.page.locator(sel).first
                if el and el.count() and el.is_visible():
                    el.scroll_into_view_if_needed(timeout=1500)
                    el.click(timeout=self.brand.defaultTimeoutMs)
                    self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)
                    return
            except Exception:
                continue
        raise RuntimeError("Could not find a visible 'Continue' button on checkout.")

    def _dismiss_checkout_otp(self) -> bool:
        """
        Dismiss non-critical verification modals on Shopify checkout (Shop Pay / sign-in OTP).
        Returns True if something was dismissed.
        """
        try:
            # Only treat as dismissible on the native checkout page
            if not self._on_checkout_page():
                return False

            dlg = self.page.get_by_role("dialog")
            if not dlg or dlg.count() == 0:
                return False

            # Limit to dialogs that look like verification/OTP
            otpish = dlg.filter(
                has_text=re.compile(
                    r"(verification code|enter.*code|6[-\s]*digit|we['’]ve sent.*code|shop\s*pay)", re.I
                )
            )
            if otpish.count() == 0:
                return False

            # Preferred exits
            exit_texts = [
                r"continue\s+as\s+guest",
                r"continue\s+without",
                r"return\s+to\s+checkout",
                r"use a different .*",
                r"not now",
                r"skip",
                r"cancel",
                r"close",
            ]

            for rx in exit_texts:
                try:
                    el = otpish.get_by_role("button", name=re.compile(rx, re.I)).first
                    if el and el.count() and el.is_visible():
                        el.click(timeout=2000)
                        self._short_wait(300)
                        return True
                except Exception:
                    pass
                try:
                    el = otpish.get_by_role("link", name=re.compile(rx, re.I)).first
                    if el and el.count() and el.is_visible():
                        el.click(timeout=2000)
                        self._short_wait(300)
                        return True
                except Exception:
                    pass

            # Fallback: X / aria-label close
            try:
                close_btn = otpish.locator('button[aria-label*="close" i], [role="button"][aria-label*="close" i]').first
                if close_btn and close_btn.count():
                    close_btn.click(timeout=1500)
                    self._short_wait(200)
                    return True
            except Exception:
                pass

            # Last resort: ESC
            try:
                self.page.keyboard.press("Escape")
                self._short_wait(150)
                return True
            except Exception:
                pass

        except Exception:
            pass

        return False


    @retry("Fill contact + shipping")  # main
    def _fill_shipping(self) -> None:
        """Fill email + delivery address on Shopify one-page checkout (Vuori) with address suggestion pick."""
        import re

        s = self.user.shipping

        # ---- EMAIL (ensures other fields unlock)
        for sel in ('input[name="checkout[email]"]', '#email', 'input[type="email"]'):
            try:
                el = self.page.locator(sel).first
                if el and el.count():
                    el.scroll_into_view_if_needed(timeout=1000)
                    el.fill(self.user.email)
                    break
            except Exception:
                pass

        # Blur to trigger validation and potential Shop Pay prompt
        try:
            self.page.keyboard.press("Tab")
            self._short_wait(150)
        except Exception:
            pass

        # Close Shop Pay puzzle/OTP if it appeared
        if self._dismiss_shop_pay_challenge():
            LOGGER.info("Dismissed Shop Pay verification modal.")

        # ---- HELPERS (unchanged except where used) ----
        def _wait_input(sel: str):
            el = self.page.locator(sel).first
            el.wait_for(state="visible", timeout=10000)
            for _ in range(30):  # ensure enabled
                try:
                    if el.is_enabled():
                        break
                except Exception:
                    pass
                self.page.wait_for_timeout(150)
            return el

        def _fill(sel: str, val: str | None):
            if val is None:
                return
            try:
                el = _wait_input(sel)
                el.scroll_into_view_if_needed(timeout=1000)
                try:
                    el.fill("")
                    self.page.wait_for_timeout(50)
                except Exception:
                    pass
                el.fill(val)
            except Exception:
                pass

        def _fill_by_label(label_rx: str, val: str | None):
            if val is None:
                return
            try:
                el = self.page.get_by_label(re.compile(label_rx, re.I)).first
                if el and el.count():
                    for _ in range(30):
                        if el.is_visible() and el.is_enabled():
                            break
                        self.page.wait_for_timeout(150)
                    el.fill(val)
            except Exception:
                pass

        # ---- Compute first/last from fullName (your current approach) ----
        first_name = s.fullName.strip()
        last_name = ""
        if " " in first_name:
            first_name, last_name = first_name.split(" ", 1)

        # ---- COUNTRY (sometimes preselected) ----
        for sel in ('select[name="checkout[shipping_address][country]"]',
                    '#checkout_shipping_address_country'):
            try:
                self.page.locator(sel).first.select_option(label="United States")
                break
            except Exception:
                pass

        # ---- FIRST / LAST ----
        _fill('input[name="checkout[shipping_address][first_name]"]', first_name)
        _fill('input[name="checkout[shipping_address][last_name]"]',  last_name or "Test")
        # Label fallbacks (kept)
        _fill_by_label(r"^\s*First name\s*$", first_name)
        _fill_by_label(r"^\s*Last name\s*$",  last_name or "Test")

        # ---- ADDRESS 1: type it, then pick the FIRST suggestion ----
        addr1_sel = 'input[name="checkout[shipping_address][address1]"]'
        _fill(addr1_sel, s.line1)

        # Wait for suggestion dropdown to show up after we've typed the address
        def _select_first_address_suggestion() -> bool:
            # Prefer role-based pattern
            for _ in range(20):  # ~2s
                listbox = self.page.locator('[role="listbox"]').filter(
                    has=self.page.locator('[role="option"]')
                )
                if listbox and listbox.count():
                    first_opt = listbox.locator('[role="option"]').first
                    if first_opt and first_opt.count() and first_opt.is_visible():
                        try:
                            first_opt.scroll_into_view_if_needed(timeout=800)
                        except Exception:
                            pass
                        first_opt.click(timeout=1500)
                        return True

                # Google Places fallback
                pac_first = self.page.locator('.pac-container .pac-item').first
                if pac_first and pac_first.count() and pac_first.is_visible():
                    try:
                        pac_first.scroll_into_view_if_needed(timeout=800)
                    except Exception:
                        pass
                    pac_first.click(timeout=1500)
                    return True

                # Last resort: keyboard (ArrowDown -> Enter) on the address input
                try:
                    addr = self.page.locator(addr1_sel).first
                    if addr and addr.count():
                        addr.press("ArrowDown")
                        self.page.wait_for_timeout(120)
                        addr.press("Enter")
                        # If that worked, city/zip will begin to populate—don’t early-return; verify below
                        return True
                except Exception:
                    pass

                self.page.wait_for_timeout(100)
            return False

        try:
            picked = _select_first_address_suggestion()
            if picked:
                LOGGER.info("Selected first address suggestion from autocomplete.")
            else:
                LOGGER.warning("No address suggestion detected; proceeding without manual city/state/zip fill as requested.")
        except Exception:
            LOGGER.warning("Address suggestion selection failed; proceeding.")

        # Optional Address 2 (unchanged)
        _fill('input[name="checkout[shipping_address][address2]"]', s.line2 or "")
        _fill_by_label(r"^\s*Address\s*$", s.line1)  # fallback by label (kept)

        # ---- Do NOT manually fill City/State/ZIP (auto by suggestion). Only Phone. ----
        _fill('input[name="checkout[shipping_address][phone]"]', s.phone)

        # ---- Handle Shopify "Use the suggested address" dialog if it appears ----
        def _handle_address_validation_dialog() -> bool:
            try:
                dlg = self.page.get_by_role("dialog").filter(
                    has_text=re.compile(r"(Suggested address|Use this address|Original address|confirm your address|We('|\s)ve updated)", re.I)
                ).first
                if not dlg or not dlg.count() or not dlg.is_visible():
                    return False

                # Prefer "Suggested address" option; otherwise choose the first radio
                chosen = False
                try:
                    # Radios by label
                    suggested = dlg.get_by_label(re.compile(r"(Suggested|Recommended|Verified)", re.I)).first
                    if suggested and suggested.count():
                        suggested.check(timeout=1200)
                        chosen = True
                except Exception:
                    pass

                if not chosen:
                    try:
                        radio_first = dlg.locator('input[type="radio"]').first
                        if radio_first and radio_first.count():
                            radio_first.check(timeout=1200)
                            chosen = True
                    except Exception:
                        pass

                # Click the primary action: "Use this address"
                for getter in (
                    dlg.get_by_role("button", name=re.compile(r"use\s+this\s+address", re.I)),
                    dlg.get_by_role("button", name=re.compile(r"continue", re.I)),
                    dlg.get_by_role("link",   name=re.compile(r"use\s+this\s+address", re.I)),
                ):
                    try:
                        btn = getter.first
                        if btn and btn.count() and btn.is_visible():
                            btn.click(timeout=2000)
                            self._short_wait(150)
                            return True
                    except Exception:
                        pass

                # ESC as last resort
                try:
                    self.page.keyboard.press("Escape")
                    self._short_wait(120)
                    return True
                except Exception:
                    pass
            except Exception:
                pass
            return False

        if _handle_address_validation_dialog():
            LOGGER.info("Confirmed suggested address in verification dialog.")

        # Small pause for Shopify to validate and mount/activate payment
        self._short_wait(600)

#------------

    def _select_first_address_suggestion(self, addr1_sel: str) -> bool:
        """
        After address1 is typed, pick the first suggestion.
        Order: [role=listbox]/[role=option] → .pac-container .pac-item → ArrowDown+Enter.
        Returns True if something was selected.
        """
        # Give listbox a moment to render
        self.page.wait_for_timeout(250)

        # 1) ARIA listbox/options
        for _ in range(20):  # ~2s
            listbox = self.page.locator("[role='listbox']").filter(
                has=self.page.locator("[role='option']")
            )
            if listbox and listbox.count():
                first_opt = listbox.locator("[role='option']").first
                if first_opt and first_opt.count() and first_opt.is_visible():
                    try:
                        first_opt.scroll_into_view_if_needed(timeout=800)
                    except Exception:
                        pass
                    first_opt.click(timeout=1500)
                    return True
            self.page.wait_for_timeout(100)

        # 2) Google Places fallback
        pac_first = self.page.locator(".pac-container .pac-item").first
        if pac_first and pac_first.count() and pac_first.is_visible():
            try:
                pac_first.scroll_into_view_if_needed(timeout=800)
            except Exception:
                pass
            pac_first.click(timeout=1500)
            return True

        # 3) Keyboard fallback on the address input
        try:
            addr = self.page.locator(addr1_sel).first
            if addr and addr.count():
                addr.press("ArrowDown")
                self.page.wait_for_timeout(120)
                addr.press("Enter")
                return True
        except Exception:
            pass

        return False


    def _confirm_suggested_address_dialog(self) -> bool:
        """
        If Shopify shows the 'Suggested vs Original address' dialog, pick Suggested and click 'Use this address'.
        Returns True if handled.
        """
        import re
        try:
            dlg = self.page.get_by_role("dialog").filter(
                has_text=re.compile(r"(Suggested address|Use this address|Original address|confirm your address|We've updated)", re.I)
            ).first
            if not dlg or not dlg.count() or not dlg.is_visible():
                return False

            # Prefer 'Suggested' radio; else first radio
            try:
                suggested = dlg.get_by_label(re.compile(r"(Suggested|Recommended|Verified)", re.I)).first
                if suggested and suggested.count():
                    suggested.check(timeout=1200)
                else:
                    radio_first = dlg.locator('input[type="radio"]').first
                    if radio_first and radio_first.count():
                        radio_first.check(timeout=1200)
            except Exception:
                pass

            # Primary action: "Use this address"
            for getter in (
                dlg.get_by_role("button", name=re.compile(r"use\s+this\s+address", re.I)),
                dlg.get_by_role("button", name=re.compile(r"continue", re.I)),
                dlg.get_by_role("link",   name=re.compile(r"use\s+this\s+address", re.I)),
            ):
                try:
                    btn = getter.first
                    if btn and btn.count() and btn.is_visible():
                        btn.click(timeout=2000)
                        self._short_wait(150)
                        return True
                except Exception:
                    pass

            # Last resort
            try:
                self.page.keyboard.press("Escape")
                self._short_wait(120)
                return True
            except Exception:
                pass
        except Exception:
            pass
        return False


    def _on_checkout_page(self) -> bool:
        try:
            return bool(re.search(r"/checkouts?/|/checkout", self.page.url, re.I))
        except Exception:
            return False


    def _dismiss_shop_pay_challenge(self) -> bool:
        """
        Close Shop Pay verification/puzzle modal if it appears after typing email.
        Safe no-op if nothing is shown.
        """
        if not self._on_checkout_page():
            return False
        try:
            dlg = self.page.get_by_role("dialog").filter(
                has_text=re.compile(r"(shop\s*pay|solve this challenge|protect your account)", re.I)
            ).first
            if not dlg or not dlg.count() or not dlg.is_visible():
                return False

            # Try the 'X' first
            for sel in ('button[aria-label*="close" i]', '[role="button"][aria-label*="close" i]'):
                try:
                    x = dlg.locator(sel).first
                    if x and x.count():
                        x.click(timeout=1500)
                        self._short_wait(150)
                        return True
                except Exception:
                    pass

            # Friendly exits (exact text not guaranteed; use regex)
            for rx in (r"continue\s+as\s+guest", r"return\s+to\s+checkout", r"not now", r"skip", r"cancel", r"close"):
                for g in (dlg.get_by_role("button", name=re.compile(rx, re.I)),
                        dlg.get_by_role("link",   name=re.compile(rx, re.I))):
                    try:
                        el = g.first
                        if el and el.count() and el.is_visible():
                            el.click(timeout=1500)
                            self._short_wait(150)
                            return True
                    except Exception:
                        pass

            # Last resort
            try:
                self.page.keyboard.press("Escape")
                self._short_wait(120)
                return True
            except Exception:
                pass
        except Exception:
            pass
        return False
    def _click_primary_cta(self, hint: str = "submit") -> None:
        """
        Click the primary CTA on Shopify checkout:
        - One-page: text 'Pay now' (id is still #continue_button)
        - Multi-step: 'Continue to shipping'/'Continue to payment'
        Waits until enabled.
        """
        btn = self.page.locator("#continue_button").first
        if not (btn and btn.count()):
            # Fallbacks
            cands = [
                self.page.get_by_role("button", name=re.compile(r"pay\s+now", re.I)).first,
                self.page.get_by_role("button", name=re.compile(r"continue\s+to\s+payment", re.I)).first,
                self.page.get_by_role("button", name=re.compile(r"continue\s+to\s+shipping", re.I)).first,
                self.page.get_by_role("button", name=re.compile(r"continue", re.I)).first,
                self.page.locator('button[type="submit"][name="button"]').first,
            ]
            for c in cands:
                if c and c.count():
                    btn = c; break

        if not (btn and btn.count()):
            raise RuntimeError("Primary checkout button not found.")

        try: btn.scroll_into_view_if_needed(timeout=1500)
        except Exception: pass

        # Wait up to ~4s for enable
        for _ in range(20):
            try:
                if btn.is_visible() and btn.is_enabled():
                    break
            except Exception: pass
            self.page.wait_for_timeout(200)

        if not btn.is_enabled():
            raise RuntimeError(f"'{hint}' button is disabled (form likely incomplete).")

        btn.click(timeout=self.brand.defaultTimeoutMs)
        self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)
        
    def _wait_until_payment_ready(self, timeout_ms: int | None = None) -> None:
        """
        Scrolls to payment and waits for Shopify card iframes to mount.
        Handles rotating iframe names by waiting for any iframe whose name includes 'card-fields'.
        """
        tmo = timeout_ms or self.brand.defaultTimeoutMs

        # Ensure the payment area is in view; selecting the "Credit card" option helps mount the frames.
        try:
            self.page.get_by_label(re.compile(r"credit\s*card", re.I)).first.check(timeout=1500)
        except Exception:
            try:
                self.page.get_by_role("radio", name=re.compile(r"credit\s*card", re.I)).first.check(timeout=1500)
            except Exception:
                pass

        # Scroll the payment block into view (helps themes that lazy-mount frames)
        try:
            pay_block = self.page.locator(':text("Payment"), [data-payment], .section--payment').first
            if pay_block and pay_block.count():
                pay_block.scroll_into_view_if_needed(timeout=1200)
        except Exception:
            pass

        # Wait for any card-fields iframe to appear
        self.page.wait_for_selector(
            'iframe[name*="card-fields"], iframe[title*="card number" i], iframe[aria-label*="card number" i]',
            timeout=tmo
        )
        
    @retry("Fill payment")
    def _fill_payment(self) -> None:
        p = self.user.payment

        # Close Shop Pay dialog if it re-appears
        if self._dismiss_shop_pay_challenge():
            LOGGER.info("Dismissed Shop Pay verification modal (on payment).")

        # Wait until the card iframes are mounted
        self._wait_until_payment_ready()

        # Make sure "Credit card" is the selected method (where present)
        try:
            self.page.get_by_label(re.compile(r"credit\s*card", re.I)).first.check(timeout=1200)
        except Exception:
            try:
                self.page.get_by_role("radio", name=re.compile(r"credit\s*card", re.I)).first.check(timeout=1200)
            except Exception:
                pass

        # Cardholder name (often not in an iframe)
        for sel in (
            'input[name="checkout[credit_card][name]"]',
            'input[placeholder*="Name on card" i]',
            'input[name="name"]',
        ):
            try:
                el = self.page.locator(sel).first
                if el and el.count():
                    el.fill(p.holderName)
                    break
            except Exception:
                pass

        #card details (in iframes)
        def _fill_in_frames(frame_sels: list[str], inner_selector: str, value: str) -> bool:
            #known frame
            for fs in frame_sels:
                try:
                    fr = self.page.frame_locator(fs)
                    if fr and fr.count():
                        el = fr.locator(inner_selector)
                        if el and el.count():
                            el.fill(value)
                            return True
                except Exception:
                    pass
            # Fallback: search every frame for the inner field
            try:
                for fr in self.page.frames:
                    try:
                        loc = fr.locator(inner_selector)
                        if loc and loc.count():
                            loc.fill(value)
                            return True
                    except Exception:
                        continue
            except Exception:
                pass
            return False

        number_iframes = [
            'iframe[name="card-fields-number"]',
            'iframe[name^="card-fields-number"]',
            'iframe[src*="card-fields-number"]',
            'iframe[title*="card number" i]',
            'iframe[aria-label*="card number" i]',
            'iframe[name*="card-fields"]',
        ]
        expiry_iframes = [
            'iframe[name="card-fields-expiry"]',
            'iframe[name^="card-fields-expiry"]',
            'iframe[src*="card-fields-expiry"]',
            'iframe[title*="expiry" i]',
            'iframe[aria-label*="expiry" i]',
            'iframe[name*="card-fields"]',
        ]
        cvv_iframes = [
            'iframe[name="card-fields-verification_value"]',
            'iframe[name^="card-fields-verification"]',
            'iframe[src*="verification_value"]',
            'iframe[title*="security code" i]',
            'iframe[aria-label*="security code" i]',
            'iframe[name*="card-fields"]',
        ]

        # Fill number
        if not _fill_in_frames(
            number_iframes,
            'input[name="number"], input[autocomplete="cc-number"], input[data-current-field="number"]',
            p.number,
        ):
            raise RuntimeError("Could not fill card number iframe")

        # Fill expiry (combined MM/YY)
        if not _fill_in_frames(
            expiry_iframes,
            'input[name="expiry"], input[autocomplete="cc-exp"]',
            f"{p.expMonth}/{p.expYear}",
        ):
            # Try split fields (rare)
            _fill_in_frames(expiry_iframes, 'input[name="expiry_month"]', p.expMonth)
            _fill_in_frames(expiry_iframes, 'input[name="expiry_year"]',  p.expYear)

        # Fill CVV
        if not _fill_in_frames(
            cvv_iframes,
            'input[name="verification_value"], input[autocomplete="cc-csc"]',
            p.cvv,
        ):
            raise RuntimeError("Could not fill card security code iframe")

        LOGGER.info(f"Payment filled (PAN masked: {mask_pan(p.number)}).")

        # Finalize or dry-run
        if self.user.settings.autoSubmit:
            for sel in ('#continue_button', 'button:has-text("Pay now")', 'button[name="button"]', 'button[type="submit"]'):
                try:
                    el = self.page.locator(sel).first
                    if el and el.count() and el.is_visible():
                        # wait until enabled
                        for _ in range(20):
                            try:
                                if el.is_enabled():
                                    break
                            except Exception:
                                pass
                            self.page.wait_for_timeout(200)

                        el.scroll_into_view_if_needed(timeout=1200)
                        el.click(timeout=self.brand.defaultTimeoutMs)
                        self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)
                        LOGGER.info("Order submitted.")
                        return
                except Exception:
                    pass
            raise RuntimeError("Could not find the final Pay/Submit button.")
        else:
            LOGGER.info("[DRY-RUN] autoSubmit=false ⇒ stopping before Pay now.")


    def _review_and_submit(self) -> int:
        try:
            self.page.wait_for_selector(self.brand.reviewPageSelector, timeout=self.brand.defaultTimeoutMs)
        except PWTimeoutError:
            LOGGER.error("Could not reach review page.")
            return ExitCodes.NAVIGATION

        if not self.auto_submit:
            LOGGER.info("[DRY-RUN] autoSubmit=false ⇒ Stopping before final submission.")
            return ExitCodes.OK

        LOGGER.info("Placing order (autoSubmit=true).")
        self.page.click(self.brand.placeOrderBtn, timeout=self.brand.defaultTimeoutMs)
        self.page.wait_for_load_state("networkidle", timeout=self.brand.defaultTimeoutMs)
        LOGGER.info("Order submitted (check account/orders for confirmation).")
        return ExitCodes.OK
    
    def _on_checkout_page(self) -> bool:
        """Heuristic: true when we're on Shopify's native checkout."""
        try:
            return bool(re.search(r"/checkouts?/|/checkout", self.page.url, re.I))
        except Exception:
            return False


    # -------------------------------------------------
    # Orchestration
    # -------------------------------------------------
    def run(self) -> int:
        with sync_playwright() as p:
            browser_type: BrowserType = p.chromium
            browser = browser_type.launch(headless=self.headless)
            context = browser.new_context(ignore_https_errors=True)
            self.page = context.new_page()
            try:
                self.page.set_default_timeout(self.brand.defaultTimeoutMs)
                self.page.set_default_navigation_timeout(self.brand.defaultTimeoutMs)
            except Exception:
                pass

            try:
                # 1) Login/guest (vuori: guest)
                self._login()
                code = self._detect_blockers()
                if code:
                    return code

                # 2) PDP add
                self._add_items()

                # 3) Cart -> Checkout
                self._open_cart()
                self._proceed_checkout()
                self._short_wait(250)
                # Do NOT aggressively close overlays on checkout; _dismiss_overlays guards this now.
                self._dismiss_overlays()

                # If we somehow landed on a pre-checkout gate (rare), _continue_as_guest will run.
                if getattr(self.brand, "isGuestCheckout", False) and not self._on_checkout_page():
                    self._continue_as_guest()

                code = self._detect_blockers()
                if code:
                    return code

                # Fill contact + delivery directly on checkout
                self._fill_shipping()

                code = self._detect_blockers()
                if code:
                    return code

                # 5) Payment
                self._fill_payment()
                code = self._detect_blockers()
                if code:
                    return code

                # 6) Review / submit
                return self._review_and_submit()

            finally:
                try:
                    context.close()
                except Exception:
                    pass
                try:
                    browser.close()
                except Exception:
                    pass

