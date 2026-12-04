import time
from datetime import datetime, timedelta, timezone

import jwt
import pyotp
from argon2 import PasswordHasher

from .config import get_settings

_ph = PasswordHasher()
_failures: dict[str, list[float]] = {}
LOCK_SECONDS = 900


def hash_password(p: str) -> str:
    return _ph.hash(p)


def verify_password(h: str, p: str) -> bool:
    try:
        return _ph.verify(h, p)
    except Exception:
        return False


def validate_password_strength(p: str) -> None:
    if len(p) < 12 or p.lower() == p or not any(c.isdigit() for c in p):
        raise ValueError("La contraseña debe tener 12+ caracteres, mayúsculas y números")


def create_token(user_id: int, token_version: int) -> str:
    s = get_settings()
    exp = datetime.now(timezone.utc) + timedelta(minutes=s.token_minutes)
    return jwt.encode({"sub": str(user_id), "tv": token_version, "exp": exp}, s.secret_key, algorithm="HS256")


def decode_token(token: str) -> dict:
    return jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="JARVIS 360")


def verify_totp(secret: str, code: str) -> bool:
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def is_locked(email: str) -> bool:
    now = time.time()
    f = [t for t in _failures.get(email, []) if now - t < LOCK_SECONDS]
    _failures[email] = f
    return len(f) >= get_settings().max_login_failures


def register_failure(email: str) -> None:
    _failures.setdefault(email, []).append(time.time())


def clear_failures(email: str) -> None:
    _failures.pop(email, None)
