from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Body, Cookie, Response
from sqlalchemy import select

from .. import schemas as s
from ..core.config import settings
from ..core.deps import DB, CurrentUser
from ..core.errors import ApiError
from ..core.security import DUMMY_HASH, create_token, decode_token, hash_password, verify_password
from ..models import RefreshToken, User

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE, PATH = "refresh_token", "/api/v1/auth"


def issue(db, user: User, response: Response) -> dict:
    lifetime = timedelta(days=settings.refresh_token_days)
    refresh, jti, expires = create_token(user.id, "refresh", lifetime)
    access, _, _ = create_token(user.id, "access", timedelta(minutes=settings.access_token_minutes))
    db.add(RefreshToken(jti=jti, user_id=user.id, expires_at=expires))
    db.commit()
    response.set_cookie(COOKIE, refresh, max_age=int(lifetime.total_seconds()), path=PATH,
                        httponly=True, secure=settings.cookie_secure, samesite="lax")
    return {"access_token": access, "user": user}


@router.post("/register", response_model=s.TokenOut, status_code=201)
def register(data: s.Register, db: DB, response: Response):
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise ApiError(409, "email_taken", "Email is already registered")
    user = User(**data.model_dump(exclude={"password"}), password_hash=hash_password(data.password))
    db.add(user)
    db.flush()
    return issue(db, user, response)


@router.post("/login", response_model=s.TokenOut)
def login(data: s.Login, db: DB, response: Response):
    user = db.scalar(select(User).where(User.email == data.email))
    valid = verify_password(data.password, user.password_hash if user else DUMMY_HASH)
    if not user or not valid or user.status != "active":
        raise ApiError(401, "invalid_credentials", "Incorrect email or password")
    return issue(db, user, response)


@router.post("/refresh", response_model=s.TokenOut)
def refresh(db: DB, response: Response, refresh_token: Annotated[str | None, Cookie()] = None):
    if not refresh_token:
        raise ApiError(401, "not_authenticated", "No refresh token")
    claims = decode_token(refresh_token, "refresh")
    stored = db.get(RefreshToken, claims["jti"], with_for_update=True)
    user = db.get(User, int(claims["sub"]))
    if not stored or stored.revoked or not user or user.status != "active":
        raise ApiError(401, "invalid_token", "Session has ended")
    stored.revoked = True  # rotation: each refresh token works once
    return issue(db, user, response)


@router.get("/me", response_model=s.UserOut)
def me(user: CurrentUser):
    return user


@router.post("/logout", status_code=204)
def logout(db: DB, response: Response, refresh_token: Annotated[str | None, Cookie()] = None):
    if refresh_token:
        try:
            stored = db.get(RefreshToken, decode_token(refresh_token, "refresh")["jti"])
            if stored:
                stored.revoked = True
                db.commit()
        except ApiError:
            pass  # already unusable; still clear the cookie
    response.delete_cookie(COOKIE, path=PATH)
