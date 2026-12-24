from datetime import datetime

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BigInt, CreatedAt, IntPk, UTCDateTime
from app.models.user import User


class Post(Base):
    __tablename__ = "posts"
    __table_args__ = (Index("ix_posts_author_id_id", "author_id", "id"),)

    id: Mapped[IntPk]
    author_id: Mapped[int] = mapped_column(BigInt, ForeignKey("users.id", ondelete="CASCADE"))
    body: Mapped[str] = mapped_column(String(2200), default="")
    image: Mapped[str | None] = mapped_column(String(80))
    # is_share outlives shared_post_id, so a share can still say its original was deleted.
    is_share: Mapped[bool] = mapped_column(default=False)
    shared_post_id: Mapped[int | None] = mapped_column(
        BigInt, ForeignKey("posts.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[CreatedAt]
    edited_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    author: Mapped[User] = relationship(lazy="joined", innerjoin=True)


class Like(Base):
    __tablename__ = "likes"

    post_id: Mapped[int] = mapped_column(
        BigInt, ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInt, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[CreatedAt]


class Comment(Base):
    __tablename__ = "comments"
    __table_args__ = (Index("ix_comments_post_id_id", "post_id", "id"),)

    id: Mapped[IntPk]
    post_id: Mapped[int] = mapped_column(BigInt, ForeignKey("posts.id", ondelete="CASCADE"))
    author_id: Mapped[int] = mapped_column(
        BigInt, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    body: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[CreatedAt]

    author: Mapped[User] = relationship(lazy="joined", innerjoin=True)
