from typing import BinaryIO

from sqlalchemy import ColumnElement, Select, case, delete, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, InvalidInput, NotFound
from app.models import Follow, FollowStatus, Post, User
from app.schemas import MeOut, Page, ProfileOut, ProfileUpdate, Relationship, UserSummary
from app.services import media

SEARCH_LIMIT = 20


def visible_to(viewer: User) -> ColumnElement[bool]:
    """SQL condition: may the viewer see what this User posts?

    Every query that returns posts uses this one rule.
    """
    follows = exists().where(
        Follow.follower_id == viewer.id,
        Follow.followee_id == User.id,
        Follow.status == FollowStatus.ACCEPTED,
    )
    return or_(User.is_private.is_(False), User.id == viewer.id, follows)


def get_by_username(db: Session, username: str) -> User:
    user = db.scalar(select(User).where(User.username == username.lower()))
    if user is None:
        raise NotFound("That account doesn't exist.")
    return user


def get_viewable(db: Session, viewer: User, username: str) -> User:
    user = get_by_username(db, username)
    if not can_view(db, viewer, user):
        raise Forbidden("This account is private.")
    return user


def can_view(db: Session, viewer: User, user: User) -> bool:
    return db.scalar(select(User.id).where(User.id == user.id, visible_to(viewer))) is not None


# Output


def summary(user: User) -> UserSummary:
    return UserSummary(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        avatar_url=media.image_url(user.avatar),
        is_private=user.is_private,
    )


def me(db: Session, user: User) -> MeOut:
    pending = _count_follows(db, Follow.followee_id == user.id, FollowStatus.PENDING)
    return MeOut(
        **summary(user).model_dump(), email=user.email, bio=user.bio, pending_requests=pending
    )


def profile(db: Session, viewer: User, username: str) -> ProfileOut:
    user = get_by_username(db, username)
    follows_you = db.get(Follow, (user.id, viewer.id))
    post_count = db.scalar(select(func.count()).where(Post.author_id == user.id)) or 0
    return ProfileOut(
        **summary(user).model_dump(),
        bio=user.bio,
        post_count=post_count,
        follower_count=_count_follows(db, Follow.followee_id == user.id),
        following_count=_count_follows(db, Follow.follower_id == user.id),
        relationship=relationship(db, viewer, user),
        follows_you=follows_you is not None and follows_you.status == FollowStatus.ACCEPTED,
        can_view_posts=can_view(db, viewer, user),
    )


def relationship(db: Session, viewer: User, user: User) -> Relationship:
    if viewer.id == user.id:
        return Relationship.SELF
    follow = db.get(Follow, (viewer.id, user.id))
    if follow is None:
        return Relationship.NONE
    if follow.status == FollowStatus.PENDING:
        return Relationship.REQUESTED
    return Relationship.FOLLOWING


def _count_follows(
    db: Session, condition: ColumnElement[bool], status: FollowStatus = FollowStatus.ACCEPTED
) -> int:
    query = select(func.count()).select_from(Follow).where(condition, Follow.status == status)
    return db.scalar(query) or 0


# Own account


def update_profile(db: Session, user: User, data: ProfileUpdate) -> None:
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    if data.is_private is False:
        # A public account has no approvals, so waiting requests go through.
        db.execute(
            update(Follow)
            .where(Follow.followee_id == user.id, Follow.status == FollowStatus.PENDING)
            .values(status=FollowStatus.ACCEPTED)
        )
    db.commit()


def set_avatar(db: Session, user: User, upload: BinaryIO) -> None:
    old = user.avatar
    user.avatar = media.save_image(upload, media.AVATAR_SIZE, square=True)
    db.commit()
    media.delete_image(old)


# Finding people


def search(db: Session, term: str) -> list[UserSummary]:
    term = term.strip().lower().removeprefix("@")
    if not term:
        return []
    starts = User.username.startswith(term, autoescape=True)
    query = (
        select(User)
        .where(
            or_(
                User.username.contains(term, autoescape=True),
                func.lower(User.full_name).contains(term, autoescape=True),
            )
        )
        .order_by(case((starts, 0), else_=1), User.username)
        .limit(SEARCH_LIMIT)
    )
    return [summary(user) for user in db.scalars(query)]


def followers(
    db: Session, user: User, cursor: int | None, limit: int, status: FollowStatus
) -> Page[UserSummary]:
    query = select(User).join(Follow, Follow.follower_id == User.id)
    return _people(
        db, query.where(Follow.followee_id == user.id, Follow.status == status), cursor, limit
    )


def following(db: Session, user: User, cursor: int | None, limit: int) -> Page[UserSummary]:
    query = select(User).join(Follow, Follow.followee_id == User.id)
    condition = (Follow.follower_id == user.id, Follow.status == FollowStatus.ACCEPTED)
    return _people(db, query.where(*condition), cursor, limit)


def _people(db: Session, query: Select[User], cursor: int | None, limit: int) -> Page[UserSummary]:
    if cursor is not None:
        query = query.where(User.id < cursor)
    users = db.scalars(query.order_by(User.id.desc()).limit(limit + 1)).all()
    return Page(
        items=[summary(user) for user in users[:limit]],
        next_cursor=users[limit - 1].id if len(users) > limit else None,
    )


# Following


def follow(db: Session, viewer: User, username: str) -> Relationship:
    user = get_by_username(db, username)
    if user.id == viewer.id:
        raise InvalidInput("You can't follow yourself.")
    if db.get(Follow, (viewer.id, user.id)) is None:
        status = FollowStatus.PENDING if user.is_private else FollowStatus.ACCEPTED
        db.add(Follow(follower_id=viewer.id, followee_id=user.id, status=status))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # A second click got there first.
    return relationship(db, viewer, user)


def unfollow(db: Session, viewer: User, username: str) -> Relationship:
    """Stop following, or cancel a request that is still waiting."""
    _delete_follow(db, follower=viewer, followee=get_by_username(db, username))
    return Relationship.NONE


def remove_follower(db: Session, viewer: User, username: str) -> None:
    """Remove a follower, or decline their request."""
    _delete_follow(db, follower=get_by_username(db, username), followee=viewer)


def accept_request(db: Session, viewer: User, username: str) -> None:
    follow = db.get(Follow, (get_by_username(db, username).id, viewer.id))
    if follow is None:
        raise NotFound("That request was cancelled.")
    follow.status = FollowStatus.ACCEPTED
    db.commit()


def _delete_follow(db: Session, *, follower: User, followee: User) -> None:
    db.execute(
        delete(Follow).where(Follow.follower_id == follower.id, Follow.followee_id == followee.id)
    )
    db.commit()
