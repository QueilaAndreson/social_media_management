from collections.abc import Sequence
from typing import Any, BinaryIO

from sqlalchemy import Select, delete, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session, contains_eager

from app.core.errors import Forbidden, InvalidInput, NotFound
from app.models import Comment, Follow, FollowStatus, Like, Post, User
from app.models.base import utc_now
from app.schemas import CommentOut, Page, PostOut, SharedPostOut
from app.services import media
from app.services.users import summary, visible_to

GONE = "That post doesn't exist, or you can't see it."


def _visible_posts(viewer: User) -> Select[Post]:
    return (
        select(Post)
        .join(Post.author)
        .options(contains_eager(Post.author))
        .where(visible_to(viewer))
    )


def get_visible(db: Session, viewer: User, post_id: int) -> Post:
    post = db.scalar(_visible_posts(viewer).where(Post.id == post_id))
    if post is None:
        # Same answer for missing and hidden, so private posts can't be detected.
        raise NotFound(GONE)
    return post


def _get_own(db: Session, viewer: User, post_id: int) -> Post:
    post = get_visible(db, viewer, post_id)
    if post.author_id != viewer.id:
        raise Forbidden("You can only change your own posts.")
    return post


# Output


def present(db: Session, viewer: User, posts: Sequence[Post]) -> list[PostOut]:
    """Build responses for a batch of posts with a fixed number of queries."""
    ids = [post.id for post in posts]
    likes = _counts(db, Like.post_id, ids)
    comments = _counts(db, Comment.post_id, ids)
    shares = _counts(db, Post.shared_post_id, ids)
    liked = set(
        db.scalars(select(Like.post_id).where(Like.user_id == viewer.id, Like.post_id.in_(ids)))
    )
    original_ids = {post.shared_post_id for post in posts if post.shared_post_id}
    originals = {
        post.id: post
        for post in db.scalars(_visible_posts(viewer).where(Post.id.in_(original_ids)))
    }

    result = []
    for post in posts:
        original = originals.get(post.shared_post_id) if post.shared_post_id else None
        result.append(
            PostOut(
                **_core(post).model_dump(),
                edited_at=post.edited_at,
                is_share=post.is_share,
                shared_post=_core(original) if original else None,
                like_count=likes.get(post.id, 0),
                comment_count=comments.get(post.id, 0),
                share_count=shares.get(post.id, 0),
                liked_by_me=post.id in liked,
                can_share=_can_share(viewer, original if post.is_share else post),
            )
        )
    return result


def present_one(db: Session, viewer: User, post: Post) -> PostOut:
    return present(db, viewer, [post])[0]


def _core(post: Post) -> SharedPostOut:
    return SharedPostOut(
        id=post.id,
        author=summary(post.author),
        body=post.body,
        image_url=media.image_url(post.image),
        created_at=post.created_at,
    )


def _counts(db: Session, column: InstrumentedAttribute[Any], ids: list[int]) -> dict[int, int]:
    query = select(column, func.count()).where(column.in_(ids)).group_by(column)
    return {post_id: count for post_id, count in db.execute(query)}


def _can_share(viewer: User, post: Post | None) -> bool:
    return post is not None and (not post.author.is_private or post.author_id == viewer.id)


# Lists


def feed(db: Session, viewer: User, cursor: int | None, limit: int) -> Page[PostOut]:
    """Newest posts from the viewer and everyone they follow."""
    followed = exists().where(
        Follow.follower_id == viewer.id,
        Follow.followee_id == Post.author_id,
        Follow.status == FollowStatus.ACCEPTED,
    )
    query = _visible_posts(viewer).where(or_(Post.author_id == viewer.id, followed))
    return _page(db, viewer, query, cursor, limit)


def by_author(
    db: Session, viewer: User, author: User, cursor: int | None, limit: int
) -> Page[PostOut]:
    query = _visible_posts(viewer).where(Post.author_id == author.id)
    return _page(db, viewer, query, cursor, limit)


def _page(
    db: Session, viewer: User, query: Select[Post], cursor: int | None, limit: int
) -> Page[PostOut]:
    if cursor is not None:
        query = query.where(Post.id < cursor)
    # One extra row shows whether another page exists.
    posts = db.scalars(query.order_by(Post.id.desc()).limit(limit + 1)).all()
    return Page(
        items=present(db, viewer, posts[:limit]),
        next_cursor=posts[limit - 1].id if len(posts) > limit else None,
    )


# Changes


def create(db: Session, author: User, body: str, upload: BinaryIO | None) -> Post:
    if not body and upload is None:
        raise InvalidInput("Write something or add a photo.")
    image = media.save_image(upload, media.POST_IMAGE_SIZE) if upload else None
    post = Post(author=author, body=body, image=image)
    db.add(post)
    try:
        db.commit()
    except Exception:
        media.delete_image(image)
        raise
    return post


def edit(db: Session, viewer: User, post_id: int, body: str) -> Post:
    post = _get_own(db, viewer, post_id)
    if not body and not post.image and not post.is_share:
        raise InvalidInput("A post without a photo needs some text.")
    if body != post.body:
        post.body = body
        post.edited_at = utc_now()
        db.commit()
    return post


def remove(db: Session, viewer: User, post_id: int) -> None:
    post = _get_own(db, viewer, post_id)
    image = post.image
    db.delete(post)
    db.commit()
    media.delete_image(image)


def share(db: Session, viewer: User, post_id: int, body: str) -> Post:
    post = get_visible(db, viewer, post_id)
    if post.is_share:
        # Sharing a share points at the original, so shares never nest.
        if post.shared_post_id is None:
            raise NotFound("The original post was deleted.")
        post = get_visible(db, viewer, post.shared_post_id)
    if not _can_share(viewer, post):
        raise Forbidden("Posts from private accounts can't be shared.")
    shared = Post(author=viewer, body=body, is_share=True, shared_post_id=post.id)
    db.add(shared)
    db.commit()
    return shared


def like(db: Session, viewer: User, post_id: int) -> Post:
    post = get_visible(db, viewer, post_id)
    if db.get(Like, (post.id, viewer.id)) is None:
        db.add(Like(post_id=post.id, user_id=viewer.id))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # A second click got there first.
    return post


def unlike(db: Session, viewer: User, post_id: int) -> Post:
    post = get_visible(db, viewer, post_id)
    db.execute(delete(Like).where(Like.post_id == post.id, Like.user_id == viewer.id))
    db.commit()
    return post


# Comments


def _comment_out(comment: Comment, post: Post, viewer: User) -> CommentOut:
    return CommentOut(
        id=comment.id,
        author=summary(comment.author),
        body=comment.body,
        created_at=comment.created_at,
        can_delete=viewer.id in (comment.author_id, post.author_id),
    )


def comments(
    db: Session, viewer: User, post_id: int, cursor: int | None, limit: int
) -> Page[CommentOut]:
    """Comments, oldest first."""
    post = get_visible(db, viewer, post_id)
    query = select(Comment).where(Comment.post_id == post.id)
    if cursor is not None:
        query = query.where(Comment.id > cursor)
    rows = db.scalars(query.order_by(Comment.id).limit(limit + 1)).all()
    return Page(
        items=[_comment_out(row, post, viewer) for row in rows[:limit]],
        next_cursor=rows[limit - 1].id if len(rows) > limit else None,
    )


def add_comment(db: Session, viewer: User, post_id: int, body: str) -> CommentOut:
    post = get_visible(db, viewer, post_id)
    comment = Comment(post_id=post.id, author=viewer, body=body)
    db.add(comment)
    db.commit()
    return _comment_out(comment, post, viewer)


def remove_comment(db: Session, viewer: User, comment_id: int) -> None:
    """The comment's author or the post's author may delete it."""
    comment = db.get(Comment, comment_id)
    if comment is None:
        raise NotFound("That comment doesn't exist.")
    if comment.author_id != viewer.id:
        post = get_visible(db, viewer, comment.post_id)
        if post.author_id != viewer.id:
            raise Forbidden("You can only delete your own comments.")
    db.delete(comment)
    db.commit()
