"""Request and response bodies. Database models never leave the API directly."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, EmailStr, Field, StringConstraints


def _lowercase(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


Username = Annotated[
    str, BeforeValidator(_lowercase), StringConstraints(pattern=r"^[a-z0-9_.]{3,30}$")
]
Email = Annotated[EmailStr, BeforeValidator(_lowercase)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Bio = Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)]
PostBody = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2200)]
CommentBody = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]


class Page[T](BaseModel):
    items: list[T]
    next_cursor: int | None = None


# Accounts


class RegisterIn(BaseModel):
    username: Username
    email: Email
    full_name: FullName
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    identifier: Annotated[str, BeforeValidator(_lowercase)] = Field(max_length=254)
    password: str = Field(max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105


class UserSummary(BaseModel):
    id: int
    username: str
    full_name: str
    avatar_url: str | None
    is_private: bool


class MeOut(UserSummary):
    email: str
    bio: str
    pending_requests: int


class ProfileUpdate(BaseModel):
    full_name: FullName | None = None
    bio: Bio | None = None
    is_private: bool | None = None


class Relationship(StrEnum):
    SELF = "self"
    NONE = "none"
    REQUESTED = "requested"
    FOLLOWING = "following"


class ProfileOut(UserSummary):
    bio: str
    post_count: int
    follower_count: int
    following_count: int
    relationship: Relationship
    follows_you: bool
    can_view_posts: bool


class FollowOut(BaseModel):
    relationship: Relationship


# Posts


class PostUpdate(BaseModel):
    body: PostBody


class ShareIn(BaseModel):
    body: PostBody = ""


class SharedPostOut(BaseModel):
    id: int
    author: UserSummary
    body: str
    image_url: str | None
    created_at: datetime


class PostOut(SharedPostOut):
    edited_at: datetime | None
    is_share: bool
    # Null on a share when the original was deleted or the viewer may not see it.
    shared_post: SharedPostOut | None
    like_count: int
    comment_count: int
    share_count: int
    liked_by_me: bool
    can_share: bool


class CommentIn(BaseModel):
    body: CommentBody


class CommentOut(BaseModel):
    id: int
    author: UserSummary
    body: str
    created_at: datetime
    can_delete: bool
