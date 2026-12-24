import uuid
from datetime import timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, NotAuthenticated
from app.core.security import hash_password, hash_token, new_refresh_token, verify_password
from app.models import RefreshToken, User
from app.models.base import utc_now
from app.schemas import LoginIn, RegisterIn


def register(db: Session, data: RegisterIn) -> User:
    user = User(
        username=data.username,
        email=data.email,
        full_name=data.full_name,
        password_hash=hash_password(data.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        taken = db.scalar(select(User.id).where(User.username == data.username))
        field = "username" if taken else "email"
        raise Conflict(f"That {field} is already in use.") from exc
    return user


def authenticate(db: Session, data: LoginIn) -> User:
    user = db.scalar(
        select(User).where(or_(User.username == data.identifier, User.email == data.identifier))
    )
    valid = verify_password(data.password, user.password_hash if user else None)
    if user is None or not valid:
        raise NotAuthenticated("Wrong username or password.")
    return user


def issue_refresh_token(db: Session, user_id: int, family: str | None = None) -> str:
    token = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            family=family or uuid.uuid4().hex,
            token_hash=hash_token(token),
            expires_at=utc_now() + timedelta(days=get_settings().refresh_token_days),
        )
    )
    db.commit()
    return token


def rotate_refresh_token(db: Session, token: str) -> tuple[int, str]:
    """Swap a refresh token for a new one.

    Each token works once. If a used token comes back, someone may have copied it,
    so every token from that login is revoked.
    """
    expired = NotAuthenticated("Your session has expired. Log in again.")
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(token)))
    if stored is None or stored.expires_at <= utc_now():
        raise expired

    # The WHERE clause lets only one of two simultaneous requests claim the token.
    claimed = db.scalar(
        update(RefreshToken)
        .where(RefreshToken.id == stored.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utc_now())
        .returning(RefreshToken.id)
    )
    if claimed is None:
        _revoke_family(db, stored.family)
        raise expired
    return stored.user_id, issue_refresh_token(db, stored.user_id, stored.family)


def logout(db: Session, token: str) -> None:
    family = db.scalar(
        select(RefreshToken.family).where(RefreshToken.token_hash == hash_token(token))
    )
    if family:
        _revoke_family(db, family)


def _revoke_family(db: Session, family: str) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family == family, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utc_now())
    )
    db.commit()
