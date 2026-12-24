from typing import Annotated

from fastapi import Depends, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import NotAuthenticated
from app.core.security import read_access_token
from app.models import User

Db = Annotated[Session, Depends(get_db)]
Cursor = Annotated[int | None, Query(description="next_cursor from the previous page")]
Limit = Annotated[int, Query(ge=1, le=50)]

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> User:
    if credentials is None:
        raise NotAuthenticated("Log in to continue.")
    user = db.get(User, read_access_token(credentials.credentials))
    if user is None:
        raise NotAuthenticated("Log in to continue.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
