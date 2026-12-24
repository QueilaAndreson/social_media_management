from typing import Annotated

from fastapi import APIRouter, Form, UploadFile, status

from app.api.deps import CurrentUser, Cursor, Db, Limit
from app.schemas import (
    CommentIn,
    CommentOut,
    Page,
    PostBody,
    PostOut,
    PostUpdate,
    ShareIn,
)
from app.services import posts

router = APIRouter()


@router.get("/feed", tags=["posts"])
def read_feed(user: CurrentUser, db: Db, cursor: Cursor = None, limit: Limit = 20) -> Page[PostOut]:
    return posts.feed(db, user, cursor, limit)


@router.post("/posts", status_code=status.HTTP_201_CREATED, tags=["posts"])
def create_post(
    user: CurrentUser,
    db: Db,
    body: Annotated[PostBody, Form()] = "",
    image: UploadFile | None = None,
) -> PostOut:
    post = posts.create(db, user, body, image.file if image else None)
    return posts.present_one(db, user, post)


@router.get("/posts/{post_id}", tags=["posts"])
def read_post(post_id: int, user: CurrentUser, db: Db) -> PostOut:
    return posts.present_one(db, user, posts.get_visible(db, user, post_id))


@router.patch("/posts/{post_id}", tags=["posts"])
def edit_post(post_id: int, data: PostUpdate, user: CurrentUser, db: Db) -> PostOut:
    return posts.present_one(db, user, posts.edit(db, user, post_id, data.body))


@router.delete("/posts/{post_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["posts"])
def delete_post(post_id: int, user: CurrentUser, db: Db) -> None:
    posts.remove(db, user, post_id)


@router.post("/posts/{post_id}/share", status_code=status.HTTP_201_CREATED, tags=["posts"])
def share_post(post_id: int, data: ShareIn, user: CurrentUser, db: Db) -> PostOut:
    return posts.present_one(db, user, posts.share(db, user, post_id, data.body))


@router.put("/posts/{post_id}/like", tags=["likes"])
def like_post(post_id: int, user: CurrentUser, db: Db) -> PostOut:
    return posts.present_one(db, user, posts.like(db, user, post_id))


@router.delete("/posts/{post_id}/like", tags=["likes"])
def unlike_post(post_id: int, user: CurrentUser, db: Db) -> PostOut:
    return posts.present_one(db, user, posts.unlike(db, user, post_id))


@router.get("/posts/{post_id}/comments", tags=["comments"])
def list_comments(
    post_id: int, user: CurrentUser, db: Db, cursor: Cursor = None, limit: Limit = 20
) -> Page[CommentOut]:
    return posts.comments(db, user, post_id, cursor, limit)


@router.post("/posts/{post_id}/comments", status_code=status.HTTP_201_CREATED, tags=["comments"])
def add_comment(post_id: int, data: CommentIn, user: CurrentUser, db: Db) -> CommentOut:
    return posts.add_comment(db, user, post_id, data.body)


@router.delete("/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["comments"])
def delete_comment(comment_id: int, user: CurrentUser, db: Db) -> None:
    posts.remove_comment(db, user, comment_id)
