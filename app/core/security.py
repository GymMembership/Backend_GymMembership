import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import settings
from .errors import ApiError


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(12)).decode()


# Compared against when the email is unknown, so login timing doesn't reveal accounts
DUMMY_HASH = hash_password(uuid.uuid4().hex)


def verify_password(password: str, hashed: str) -> bool:
    raw = password.encode()
    return len(raw) <= 72 and bcrypt.checkpw(raw, hashed.encode())


def create_token(user_id: int, kind: str, lifetime: timedelta) -> tuple[str, str, datetime]:
    jti, expires = str(uuid.uuid4()), datetime.now(timezone.utc) + lifetime
    token = jwt.encode({"sub": str(user_id), "type": kind, "jti": jti, "exp": expires},
                       settings.jwt_secret, algorithm="HS256")
    return token, jti, expires


def decode_token(token: str, kind: str) -> dict:
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"],
                            options={"require": ["sub", "type", "jti", "exp"]})
    except jwt.PyJWTError:
        raise ApiError(401, "invalid_token", "Token is invalid or expired")
    if claims["type"] != kind:
        raise ApiError(401, "invalid_token", "Wrong token type")
    return claims
