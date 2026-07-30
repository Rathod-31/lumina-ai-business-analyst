"""JWT auth + password hashing (Phase 6.3)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from config.settings import settings

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")

from database.system_db import db_get_user_hash, db_register_user


def hash_password(pw: str) -> str:
    return _pwd.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    return _pwd.verify(pw, hashed)


def register_user(username: str, password: str) -> bool:
    if db_get_user_hash(username) is not None:
        return False
    hashed = hash_password(password)
    return db_register_user(username, hashed)


def authenticate(username: str, password: str) -> bool:
    h = db_get_user_hash(username)
    return bool(h and verify_password(password, h))



def create_access_token(subject: str, expires_minutes: Optional[int] = None) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=expires_minutes or settings.JWT_EXPIRE_MINUTES)
    payload = {"sub": subject, "exp": exp}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> Optional[str]:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        return payload.get("sub")
    except JWTError:
        return None
