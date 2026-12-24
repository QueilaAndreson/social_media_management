"""Fill an empty database with demo people and posts: python -m app.seed"""

import io
import random
import sys
from datetime import timedelta

from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_engine
from app.models import Comment, Follow, FollowStatus, Like, Post, User
from app.models.base import utc_now
from app.schemas import RegisterIn
from app.services import auth, media

PASSWORD = "adda-demo-123"

PEOPLE = [
    ("meera", "Meera Iyer", "Kites, ferries and too much filter coffee.", False),
    ("kabir", "Kabir Sen", "Learning to cook one regional dish a week.", False),
    ("tara", "Tara Fernandes", "Hill walks. Bad puns.", False),
    ("dev", "Dev Malhotra", "Private account, friendly person.", True),
]

Scene = tuple[str, str, str, str]
EVENING: Scene = ("#f7b32b", "#e4572e", "#2d3a8c", "#17224f")
MORNING: Scene = ("#bfe3f5", "#fff1b8", "#2f8f6b", "#17503d")


def draw_landscape(scene: Scene, seed: int) -> bytes:
    """A simple landscape, so the demo needs no borrowed photos."""
    sky, sun, far, near = scene
    rng = random.Random(seed)
    image = Image.new("RGB", (1200, 900), sky)
    draw = ImageDraw.Draw(image)
    x = rng.randint(350, 850)
    draw.ellipse((x - 130, 260, x + 130, 520), fill=sun)
    for color, base, spread in ((far, 520, 120), (near, 680, 80)):
        ridge = [(step * 200, base + rng.randint(-spread, spread)) for step in range(7)]
        draw.polygon([(0, 900), *ridge, (1200, 900)], fill=color)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def seed(db: Session) -> None:
    people = {}
    for username, full_name, bio, private in PEOPLE:
        data = RegisterIn(
            username=username,
            full_name=full_name,
            email=f"{username}@example.com",
            password=PASSWORD,
        )
        user = auth.register(db, data)
        user.bio, user.is_private = bio, private
        people[username] = user
    meera, kabir, tara, dev = people.values()

    def add_post(author: User, hours_ago: int, body: str, scene: Scene | None = None) -> Post:
        image = None
        if scene:
            picture = io.BytesIO(draw_landscape(scene, hours_ago))
            image = media.save_image(picture, media.POST_IMAGE_SIZE)
        post = Post(
            author=author,
            body=body,
            image=image,
            created_at=utc_now() - timedelta(hours=hours_ago),
        )
        db.add(post)
        db.flush()
        return post

    add_post(dev, 50, "Only people I've accepted can read this one.")
    walk = add_post(tara, 27, "Up before the sun, for once. Worth it.", MORNING)
    add_post(kabir, 9, "Week 14: undhiyu. Four hours of chopping, gone in ten minutes.")
    ferry = add_post(meera, 3, "Last ferry home. The whole deck went quiet for this.", EVENING)
    share = add_post(kabir, 1, "This is why I keep saying we should take the ferry.")
    share.is_share, share.shared_post_id = True, ferry.id

    accepted, pending = FollowStatus.ACCEPTED, FollowStatus.PENDING
    for follower, followee, status in (
        (meera, kabir, accepted),
        (meera, tara, accepted),
        (meera, dev, accepted),
        (kabir, meera, accepted),
        (tara, meera, accepted),
        (tara, dev, pending),
    ):
        db.add(Follow(follower_id=follower.id, followee_id=followee.id, status=status))
    for post, fans in ((ferry, (kabir, tara, dev)), (walk, (meera, kabir)), (share, (meera,))):
        db.add_all(Like(post_id=post.id, user_id=fan.id) for fan in fans)
    db.add(Comment(post_id=ferry.id, author=tara, body="Which jetty is this from?"))
    db.flush()
    db.add(Comment(post_id=ferry.id, author=meera, body="The old one, near the fish market."))
    db.commit()


def main() -> None:
    with Session(get_engine(), expire_on_commit=False) as db:
        if db.scalar(select(User.id).limit(1)):
            sys.exit("The database already has accounts, so nothing was added.")
        seed(db)
    print(f"Added demo accounts. Log in as meera with the password {PASSWORD}")


if __name__ == "__main__":
    main()
