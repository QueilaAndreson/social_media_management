import io

import pytest
from PIL import Image
from sqlalchemy import event

from app.core.config import get_settings
from app.core.db import get_engine


def test_create_edit_and_delete_a_post(signup):
    asha = signup("asha")
    post = asha.post("  First  ")
    assert post["body"] == "First"
    assert post["edited_at"] is None

    edited = asha.call("PATCH", f"/posts/{post['id']}", json={"body": "Second"}).json()
    assert edited["body"] == "Second"
    assert edited["edited_at"] is not None

    assert asha.call("DELETE", f"/posts/{post['id']}").status_code == 204
    assert asha.call("GET", f"/posts/{post['id']}").status_code == 404


def test_only_the_author_can_change_a_post(signup):
    asha, ravi = signup("asha"), signup("ravi")
    path = f"/posts/{asha.post()['id']}"
    assert ravi.call("PATCH", path, json={"body": "Hacked"}).status_code == 403
    assert ravi.call("DELETE", path).status_code == 403
    assert asha.get(path)["body"] == "Hello"


def test_empty_posts_are_rejected(signup, png):
    asha = signup("asha")
    assert asha.call("POST", "/posts", data={"body": "  "}).status_code == 422
    text = asha.post()
    assert asha.call("PATCH", f"/posts/{text['id']}", json={"body": ""}).status_code == 422
    photo = asha.post("Caption", png)
    assert asha.call("PATCH", f"/posts/{photo['id']}", json={"body": ""}).status_code == 200


def test_photo_is_stored_and_removed_with_its_post(signup, png):
    asha = signup("asha")
    post = asha.post("", png)
    response = asha.client.get(post["image_url"])
    assert Image.open(io.BytesIO(response.content)).size == (40, 20)

    asha.call("DELETE", f"/posts/{post['id']}")
    assert asha.client.get(post["image_url"]).status_code == 404


def test_photo_metadata_is_stripped(signup):
    exif = Image.Exif()
    exif[0x010F] = "Camera maker"
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10)).save(buffer, "JPEG", exif=exif)
    asha = signup("asha")
    stored = asha.client.get(asha.post("", buffer.getvalue())["image_url"]).content
    assert not Image.open(io.BytesIO(stored)).getexif()


def test_bad_uploads_are_rejected(signup, png, monkeypatch):
    asha = signup("asha")

    def upload(data: bytes) -> int:
        files = {"image": ("photo.png", data, "image/png")}
        return asha.call("POST", "/posts", files=files).status_code

    assert upload(b"<script>alert(1)</script>") == 422
    assert upload(png[: len(png) // 2]) == 422
    monkeypatch.setattr(get_settings(), "max_image_pixels", 100)
    assert upload(png) == 422
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 10)
    assert upload(png) == 422


def test_feed_shows_own_and_followed_posts_newest_first(signup):
    asha, ravi, meera = signup("asha"), signup("ravi"), signup("meera")
    asha.post("Mine")
    ravi.post("Followed")
    meera.post("Not followed")
    asha.follow(ravi)
    assert [p["body"] for p in asha.get("/feed")["items"]] == ["Followed", "Mine"]


def test_feed_paging_has_no_gaps_or_repeats(signup):
    asha = signup("asha")
    for number in range(5):
        asha.post(str(number))
    seen, cursor = [], None
    while True:
        page = asha.get("/feed?limit=2" + (f"&cursor={cursor}" if cursor else ""))
        seen += [post["body"] for post in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == ["4", "3", "2", "1", "0"]


def test_feed_query_count_does_not_grow_with_posts(signup):
    asha, ravi = signup("asha"), signup("ravi")
    asha.follow(ravi)

    def count_queries() -> int:
        statements = []
        listener = lambda *args: statements.append(args[2])  # noqa: E731
        event.listen(get_engine(), "before_cursor_execute", listener)
        asha.get("/feed")
        event.remove(get_engine(), "before_cursor_execute", listener)
        return len(statements)

    ravi.post()
    few = count_queries()
    for _ in range(8):
        ravi.post()
    assert count_queries() == few


def test_likes_count_once_per_person(signup):
    asha, ravi = signup("asha"), signup("ravi")
    path = f"/posts/{asha.post()['id']}"
    ravi.call("PUT", f"{path}/like")
    liked = ravi.call("PUT", f"{path}/like").json()
    assert (liked["like_count"], liked["liked_by_me"]) == (1, True)
    assert asha.get(path)["liked_by_me"] is False
    assert ravi.call("DELETE", f"{path}/like").json()["like_count"] == 0


def test_comments_are_oldest_first_and_paged(signup):
    asha, ravi = signup("asha"), signup("ravi")
    path = f"/posts/{asha.post()['id']}"
    for body in ("one", "two", "three"):
        assert ravi.call("POST", f"{path}/comments", json={"body": body}).status_code == 201
    first = asha.get(f"{path}/comments?limit=2")
    second = asha.get(f"{path}/comments?limit=2&cursor={first['next_cursor']}")
    assert [c["body"] for c in first["items"] + second["items"]] == ["one", "two", "three"]
    assert asha.get(path)["comment_count"] == 3
    assert ravi.call("POST", f"{path}/comments", json={"body": " "}).status_code == 422


@pytest.mark.parametrize(("who", "status"), [("asha", 204), ("ravi", 204), ("meera", 403)])
def test_comment_author_and_post_author_can_delete_a_comment(signup, who, status):
    people = {name: signup(name) for name in ("asha", "ravi", "meera")}
    path = f"/posts/{people['asha'].post()['id']}/comments"
    comment = people["ravi"].call("POST", path, json={"body": "Hi"}).json()
    assert people[who].call("DELETE", f"/comments/{comment['id']}").status_code == status


def test_private_posts_are_hidden_from_strangers_everywhere(signup):
    asha, ravi = signup("asha"), signup("ravi", private=True)
    path = f"/posts/{ravi.post('Secret')['id']}"
    calls = [
        ("GET", path, None),
        ("PATCH", path, {"body": "x"}),
        ("DELETE", path, None),
        ("PUT", f"{path}/like", None),
        ("DELETE", f"{path}/like", None),
        ("GET", f"{path}/comments", None),
        ("POST", f"{path}/comments", {"body": "x"}),
        ("POST", f"{path}/share", {}),
    ]
    for method, url, body in calls:
        assert asha.call(method, url, json=body).status_code == 404, f"{method} {url}"


def test_sharing_embeds_the_original(signup):
    asha, ravi, meera = signup("asha"), signup("ravi"), signup("meera")
    original = asha.post("Original")
    shared = ravi.call("POST", f"/posts/{original['id']}/share", json={"body": "Look"}).json()
    assert shared["shared_post"]["body"] == "Original"

    again = meera.call("POST", f"/posts/{shared['id']}/share", json={}).json()
    assert again["shared_post"]["id"] == original["id"]
    assert asha.get(f"/posts/{original['id']}")["share_count"] == 2


def test_share_survives_deletion_of_the_original(signup):
    asha, ravi = signup("asha"), signup("ravi")
    original = asha.post()
    shared = ravi.call("POST", f"/posts/{original['id']}/share", json={}).json()
    asha.call("DELETE", f"/posts/{original['id']}")
    remaining = ravi.get(f"/posts/{shared['id']}")
    assert remaining["is_share"] is True
    assert remaining["shared_post"] is None
    assert ravi.call("POST", f"/posts/{shared['id']}/share", json={}).status_code == 404


def test_shares_never_leak_private_posts(signup):
    asha, ravi, meera = signup("asha"), signup("ravi"), signup("meera")
    original = asha.post("Was public")
    ravi.follow(asha)
    shared = ravi.call("POST", f"/posts/{original['id']}/share", json={}).json()
    asha.set_private()

    assert meera.get(f"/posts/{shared['id']}")["shared_post"] is None
    assert ravi.get(f"/posts/{shared['id']}")["shared_post"]["body"] == "Was public"
    assert ravi.get(f"/posts/{original['id']}")["can_share"] is False
    assert ravi.call("POST", f"/posts/{original['id']}/share", json={}).status_code == 403


def test_avatar_is_cropped_square_and_replaced(signup, png):
    asha = signup("asha")

    def upload() -> str:
        files = {"image": ("me.png", png, "image/png")}
        return asha.call("PUT", "/users/me/avatar", files=files).json()["avatar_url"]

    first = upload()
    assert Image.open(io.BytesIO(asha.client.get(first).content)).size == (400, 400)
    second = upload()
    assert asha.client.get(first).status_code == 404
    assert asha.client.get(second).status_code == 200


def test_health(client):
    response = client.get("/api/health")
    assert response.json() == {"status": "ok"}
    assert response.headers["x-content-type-options"] == "nosniff"


def test_home_opens_the_docs(client):
    response = client.get("/", follow_redirects=False)
    assert response.headers["location"] == "/api/docs"
