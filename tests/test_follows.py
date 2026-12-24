def test_following_a_public_account_is_immediate(signup):
    asha, ravi = signup("asha"), signup("ravi")
    assert asha.follow(ravi) == "following"
    assert asha.follow(ravi) == "following"  # Repeating it changes nothing.
    profile = asha.get("/users/ravi")
    assert (profile["follower_count"], profile["relationship"]) == (1, "following")
    assert ravi.get("/users/asha")["follows_you"] is True


def test_private_account_must_accept_the_request(signup):
    asha, ravi = signup("asha"), signup("ravi", private=True)
    ravi.post("Secret")
    assert asha.follow(ravi) == "requested"
    assert asha.call("GET", "/users/ravi/posts").status_code == 403
    assert asha.get("/users/ravi")["follower_count"] == 0
    assert ravi.get("/users/me")["pending_requests"] == 1
    assert [u["username"] for u in ravi.get("/follow-requests")["items"]] == ["asha"]

    ravi.accept(asha)
    assert asha.get("/users/ravi")["relationship"] == "following"
    assert len(asha.get("/users/ravi/posts")["items"]) == 1
    assert ravi.get("/follow-requests")["items"] == []


def test_requests_can_be_declined_or_cancelled(signup):
    asha, ravi = signup("asha"), signup("ravi", private=True)
    asha.follow(ravi)
    assert ravi.call("DELETE", "/followers/asha").status_code == 204
    assert asha.get("/users/ravi")["relationship"] == "none"

    asha.follow(ravi)
    assert asha.call("DELETE", "/users/ravi/follow").json()["relationship"] == "none"
    assert ravi.call("POST", "/follow-requests/asha/accept").status_code == 404


def test_nobody_can_accept_their_own_request(signup):
    asha, ravi = signup("asha"), signup("ravi", private=True)
    asha.follow(ravi)
    assert asha.call("POST", "/follow-requests/ravi/accept").status_code == 404
    assert asha.get("/users/ravi")["relationship"] == "requested"


def test_removing_a_follower_hides_private_posts_again(signup):
    asha, ravi = signup("asha"), signup("ravi", private=True)
    asha.follow(ravi)
    ravi.accept(asha)
    ravi.call("DELETE", "/followers/asha")
    assert asha.call("GET", "/users/ravi/posts").status_code == 403
    assert asha.call("GET", "/users/ravi/followers").status_code == 403


def test_going_public_accepts_waiting_requests(signup):
    asha, ravi = signup("asha"), signup("ravi", private=True)
    asha.follow(ravi)
    ravi.set_private(False)
    assert asha.get("/users/ravi")["relationship"] == "following"


def test_cannot_follow_yourself_or_a_missing_account(signup):
    asha = signup("asha")
    assert asha.call("PUT", "/users/asha/follow").status_code == 422
    assert asha.call("PUT", "/users/nobody/follow").status_code == 404


def test_search_matches_names_and_treats_wildcards_literally(signup):
    asha = signup("asha")
    signup("natasha")
    signup("ravi")
    assert [u["username"] for u in asha.get("/users?q=@Asha")] == ["asha", "natasha"]
    assert asha.get("/users?q=%25") == []


def test_follower_lists_are_paged(signup):
    ravi = signup("ravi")
    for name in ("one", "two", "three"):
        signup(name).follow(ravi)
    first = ravi.get("/users/ravi/followers?limit=2")
    second = ravi.get(f"/users/ravi/followers?limit=2&cursor={first['next_cursor']}")
    names = [u["username"] for u in first["items"] + second["items"]]
    assert sorted(names) == ["one", "three", "two"]
    assert second["next_cursor"] is None
