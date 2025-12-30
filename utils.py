# utils.py
from __future__ import annotations
import os
import time
import logging
from functools import wraps
from typing import Callable, TypeVar, Any

T = TypeVar("T")

def setup_logger() -> logging.Logger:
    logger = logging.getLogger("checkout")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        ch = logging.StreamHandler()
        fmt = logging.Formatter("[%(levelname)s] %(message)s")
        ch.setFormatter(fmt)
        logger.addHandler(ch)
    return logger

LOGGER = setup_logger()

def parse_bool_env(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "y", "t")

def mask_email(email: str) -> str:
    try:
        local, domain = email.split("@", 1)
        if len(local) <= 2:
            return "*" * len(local) + "@" + domain
        return local[0] + "*"*(len(local)-2) + local[-1] + "@" + domain
    except Exception:
        return "***"

def mask_phone(phone: str) -> str:
    if len(phone) <= 4:
        return "***"
    return "*" * (len(phone)-4) + phone[-4:]

def mask_pan(pan: str) -> str:
    if len(pan) <= 4:
        return "***"
    return "*" * (len(pan)-4) + pan[-4:]

class ExitCodes:
    OK = 0
    CAPTCHA = 10
    OTP = 11
    RATELIMIT = 12
    VALIDATION = 20
    NAVIGATION = 30
    UNKNOWN = 99

def retry(step_name: str, tries: int = 3, base_delay: float = 0.6, factor: float = 2.0, on: tuple[type[Exception], ...] = (Exception,)):
    """
    Exponential backoff retry decorator for fragile steps (clicks, fills, navigations).
    """
    def decorator(fn: Callable[..., T]) -> Callable[..., T]:
        @wraps(fn)
        def wrapper(*args, **kwargs) -> T:
            delay = base_delay
            last_exc: Any = None
            for attempt in range(1, tries + 1):
                try:
                    LOGGER.info(f"→ {step_name} (attempt {attempt}/{tries})")
                    return fn(*args, **kwargs)
                except on as e:
                    last_exc = e
                    LOGGER.warning(f"[retry] {step_name} failed: {e}. Sleeping {delay:.1f}s")
                    time.sleep(delay)
                    delay *= factor
            LOGGER.error(f"[fatal] {step_name} failed after {tries} attempts: {last_exc}")
            raise last_exc
        return wrapper
    return decorator
