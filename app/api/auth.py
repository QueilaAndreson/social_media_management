from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Response, status

from app.api.deps import Db
from app.core.config import get_settings
from app.core.errors import NotAuthenticated
from app.core.rate_limit import limit_auth_attempts
from app.core.security import create_access_token
from app.schemas import LoginIn, RegisterIn, TokenOut
from app.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE = "refresh_token"
COOKIE_PATH = "/api/v1/auth"

RefreshCookie = Annotated[str | None, Cookie(alias=COOKIE, include_in_schema=False)]


def _start_session(response: Response, user_id: int, refresh_token: str) -> TokenOut:
    settings = get_settings()
    # Scripts can't read the cookie, and other sites can't make the browser send it.
    response.set_cookie(
        COOKIE,
        refresh_token,
        max_age=settings.refresh_token_days * 24 * 3600,
        path=COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )
    return TokenOut(access_token=create_access_token(user_id))


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_auth_attempts)],
)
def register(data: RegisterIn, response: Response, db: Db) -> TokenOut:
    user = auth.register(db, data)
    return _start_session(response, user.id, auth.issue_refresh_token(db, user.id))


@router.post("/login", dependencies=[Depends(limit_auth_attempts)])
def login(data: LoginIn, response: Response, db: Db) -> TokenOut:
    user = auth.authenticate(db, data)
    return _start_session(response, user.id, auth.issue_refresh_token(db, user.id))


@router.post("/refresh")
def refresh(response: Response, db: Db, refresh_token: RefreshCookie = None) -> TokenOut:
    if refresh_token is None:
        raise NotAuthenticated("Log in to continue.")
    user_id, new_token = auth.rotate_refresh_token(db, refresh_token)
    return _start_session(response, user_id, new_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, db: Db, refresh_token: RefreshCookie = None) -> None:
    if refresh_token:
        auth.logout(db, refresh_token)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
