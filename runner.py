from __future__ import annotations
import argparse
import json
import os
from dotenv import load_dotenv

from adapter import adapt_external_payload
from models import UserData
from config import get_brand_selectors
from checkout import CheckoutRunner
from utils import LOGGER, ExitCodes


def _looks_like_external_payload(d: dict) -> bool:
    """Heuristic: new external shape has shippingAddress/paymentDetails keys."""
    return "shippingAddress" in d and "paymentDetails" in d


def load_user_from_json(path: str | None) -> UserData:
    if not path:
        raise ValueError("Missing --user-json. Provide your external JSON payload file.")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if _looks_like_external_payload(data):
        return adapt_external_payload(data)
    else:
        return UserData(**data)


def main() -> int:
    parser = argparse.ArgumentParser(description="Single-brand checkout automation (Playwright).")
    parser.add_argument("--brand", required=True, help="Brand key (e.g., vuori)")
    parser.add_argument("--user-json", required=True, help="Path to user JSON (external or internal shape)")
    parser.add_argument("--base-url", required=False, help="Override APP_BASE_URL from env")
    args = parser.parse_args()

    load_dotenv()
    base_url = (args.base_url or os.getenv("APP_BASE_URL", "")).rstrip("/")
    if not base_url:
        LOGGER.error("APP_BASE_URL not set. Put it in .env or pass --base-url.")
        return ExitCodes.VALIDATION

    try:
        user = load_user_from_json(args.user_json)
    except Exception as e:
        LOGGER.error(f"User JSON validation failed: {e}")
        return ExitCodes.VALIDATION

    LOGGER.info("By proceeding, you confirm you have authorization to test this account and environment.")
    LOGGER.info("Do NOT use real payment cards; use sandbox/test cards if available.")

    brand = get_brand_selectors(args.brand)
    runner = CheckoutRunner(brand=brand, user=user, base_url=base_url)

    try:
        code = runner.run()
        if code == ExitCodes.OK:
            LOGGER.info("✅ Flow completed.")
        return code
    except SystemExit as e:
        return int(e.code) if isinstance(e.code, int) else ExitCodes.UNKNOWN
    except Exception as e:
        LOGGER.error(f"Unhandled error: {e}")
        return ExitCodes.UNKNOWN


if __name__ == "__main__":
    raise SystemExit(main())
