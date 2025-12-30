from __future__ import annotations
from typing import Any
from models import UserData

_US_STATE_MAP = {
    "alabama":"AL","alaska":"AK","arizona":"AZ","arkansas":"AR","california":"CA","colorado":"CO",
    "connecticut":"CT","delaware":"DE","district of columbia":"DC","florida":"FL","georgia":"GA",
    "hawaii":"HI","idaho":"ID","illinois":"IL","indiana":"IN","iowa":"IA","kansas":"KS","kentucky":"KY",
    "louisiana":"LA","maine":"ME","maryland":"MD","massachusetts":"MA","michigan":"MI","minnesota":"MN",
    "mississippi":"MS","missouri":"MO","montana":"MT","nebraska":"NE","nevada":"NV","new hampshire":"NH",
    "new jersey":"NJ","new mexico":"NM","new york":"NY","north carolina":"NC","north dakota":"ND",
    "ohio":"OH","oklahoma":"OK","oregon":"OR","pennsylvania":"PA","rhode island":"RI","south carolina":"SC",
    "south dakota":"SD","tennessee":"TN","texas":"TX","utah":"UT","vermont":"VT","virginia":"VA",
    "washington":"WA","west virginia":"WV","wisconsin":"WI","wyoming":"WY",
}

def _to_state_code(s: str) -> str:
    s = (s or "").strip()
    if len(s) == 2:
        return s.upper()
    return _US_STATE_MAP.get(s.lower(), s[:2].upper())

def _to_country_code(c: str) -> str:
    if not c:
        return "US"
    c = c.strip().lower()
    if c in {"united states","united states of america","usa","u.s.","u.s.a."}:
        return "US"
    return c.upper()

def _yy(year: str) -> str:
    y = (year or "").strip()
    if len(y) == 4 and y.isdigit():
        return y[-2:]
    return y

def adapt_external_payload(data: dict[str, Any]) -> UserData:
    """
    Adapt external payload:
    {
      "shippingAddress": {...},
      "paymentDetails": {...},
      "preferences": {...},
      "settings": {...}
    }
    -> internal UserData model
    """
    sa = data["shippingAddress"]
    pd = data["paymentDetails"]
    prefs = data.get("preferences") or {}
    stg = data.get("settings") or {}

    internal = {  # NOTE: '=' assignment (not ':')
        "email": sa["email"],
        "password": None,  # guest checkout
        "shipping": {
            "fullName": f'{sa.get("firstName","").strip()} {sa.get("lastName","").strip()}'.strip(),
            "line1": sa["address1"],
            "line2": sa.get("address2") or None,
            "city": sa["city"],
            "state": _to_state_code(sa["state"]),
            "postalCode": sa["zipCode"],
            "country": _to_country_code(sa.get("country", "US")),
            "phone": sa["phone"],
        },
        "payment": {
            "holderName": pd.get("cardholderName"),
            "number": pd["cardNumber"],
            "expMonth": pd["expiryMonth"].zfill(2),
            "expYear": _yy(pd["expiryYear"]),
            "cvv": pd["cvv"],
        },
        "cart": data.get("cart") or [
            {"sku": "womens-halo-essential-wideleg-short-black-heather", "quantity": 1}
        ],
        "preferences": {
            "preferredSize": prefs.get("preferredSize"),
            "fallbackSize": prefs.get("fallbackSize"),
            "preferredLength": prefs.get("preferredLength"),
            "fallbackLength": prefs.get("fallbackLength"),
        },
        "settings": {
            "headless": bool(stg.get("headless", True)),
            "waitTimeMs": int(stg.get("waitTime", 800)),
            "autoSubmit": bool(stg.get("autoSubmit", False)),
        },
    }
    return UserData(**internal)
