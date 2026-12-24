from typing import Annotated

from fastapi import APIRouter, Query, UploadFile, status

from app.api.deps import CurrentUser, Cursor, Db, Limit
from app.models import FollowStatus
from app.schemas import (
    FollowOut,
    MeOut,
    Page,
    PostOut,
    ProfileOut,
    ProfileUpdate,
    UserSummary,
)
from app.services import posts, users

router = APIRouter()


@router.get("/users/me", tags=["account"])
def read_me(user: CurrentUser, db: Db) -> MeOut:
    return users.me(db, user)


@router.patch("/users/me", tags=["account"])
def update_me(data: ProfileUpdate, user: CurrentUser, db: Db) -> MeOut:
    users.update_profile(db, user, data)
    return users.me(db, user)


@router.put("/users/me/avatar", tags=["account"])
def update_avatar(image: UploadFile, user: CurrentUser, db: Db) -> MeOut:
    users.set_avatar(db, user, image.file)
    return users.me(db, user)


@router.get("/users", tags=["users"])
def search_users(
    q: Annotated[str, Query(max_length=80)], user: CurrentUser, db: Db
) -> list[UserSummary]:
    return users.search(db, q)


@router.get("/users/{username}", tags=["users"])
def read_profile(username: str, user: CurrentUser, db: Db) -> ProfileOut:
    return users.profile(db, user, username)


@router.get("/users/{username}/posts", tags=["users"])
def list_user_posts(
    username: str, user: CurrentUser, db: Db, cursor: Cursor = None, limit: Limit = 20
) -> Page[PostOut]:
    author = users.get_viewable(db, user, username)
    return posts.by_author(db, user, author, cursor, limit)


@router.get("/users/{username}/followers", tags=["users"])
def list_followers(
    username: str, user: CurrentUser, db: Db, cursor: Cursor = None, limit: Limit = 20
) -> Page[UserSummary]:
    owner = users.get_viewable(db, user, username)
    return users.followers(db, owner, cursor, limit, FollowStatus.ACCEPTED)


@router.get("/users/{username}/following", tags=["users"])
def list_following(
    username: str, user: CurrentUser, db: Db, cursor: Cursor = None, limit: Limit = 20
) -> Page[UserSummary]:
    return users.following(db, users.get_viewable(db, user, username), cursor, limit)


@router.put("/users/{username}/follow", tags=["follows"])
def follow(username: str, user: CurrentUser, db: Db) -> FollowOut:
    """Follow a public account, or send a request to a private one."""
    return FollowOut(relationship=users.follow(db, user, username))


@router.delete("/users/{username}/follow", tags=["follows"])
def unfollow(username: str, user: CurrentUser, db: Db) -> FollowOut:
    return FollowOut(relationship=users.unfollow(db, user, username))


@router.get("/follow-requests", tags=["follows"])
def list_requests(
    user: CurrentUser, db: Db, cursor: Cursor = None, limit: Limit = 20
) -> Page[UserSummary]:
    return users.followers(db, user, cursor, limit, FollowStatus.PENDING)


@router.post(
    "/follow-requests/{username}/accept",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["follows"],
)
def accept_request(username: str, user: CurrentUser, db: Db) -> None:
    users.accept_request(db, user, username)


@router.delete("/followers/{username}", status_code=status.HTTP_204_NO_CONTENT, tags=["follows"])
def remove_follower(username: str, user: CurrentUser, db: Db) -> None:
    """Remove a follower, or decline their request."""
    users.remove_follower(db, user, username)
