# Adda API

The backend of a social network, in Python: FastAPI, SQLAlchemy and PostgreSQL.

## What it does

- Accounts with login, a profile, a photo and a public or private setting
- Posts with or without a photo, which their author can edit or delete
- Instant follows for public accounts, and requests to accept or decline for private ones
- Likes, comments and shares
- A home feed and people search

## Run it on your computer

You need [Python 3.12+](https://www.python.org/downloads/). This route uses SQLite, so there is no database to install.

```
pip install uv
uv sync --extra dev
```

Copy `.env.example` to a new file named `.env`. Run this to create a secret key, and paste the result after `SECRET_KEY=`:

```
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Then create the database, add some demo accounts and start the API:

```
uv run alembic upgrade head
uv run python -m app.seed
uv run uvicorn app.main:app --reload
```

## Try it

Open http://localhost:8000. It shows an interactive page listing every endpoint.

1. Open `POST /api/v1/auth/login`, choose **Try it out**, and send:
   ```json
   {"identifier": "meera", "password": "adda-demo-123"}
   ```
2. Copy the `access_token` from the response.
3. Choose **Authorize** at the top of the page and paste it in.
4. Try `GET /api/v1/feed`, or create a post with `POST /api/v1/posts`.

The token lasts 15 minutes. After that, call `POST /api/v1/auth/refresh` for a new one. The other demo accounts are `kabir`, `tara` and `dev` (private), with the same password.

## Endpoints

All paths start with `/api/v1`.

| Area | Endpoints |
| --- | --- |
| Login | `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout` |
| Own account | `GET` `PATCH /users/me`, `PUT /users/me/avatar` |
| People | `GET /users?q=`, `/users/{username}`, and its `/posts`, `/followers`, `/following` |
| Follow | `PUT` `DELETE /users/{username}/follow` |
| Requests | `GET /follow-requests`, `POST /follow-requests/{username}/accept` |
| Decline or remove | `DELETE /followers/{username}` |
| Posts | `GET /feed`, `POST /posts`, `GET` `PATCH` `DELETE /posts/{id}` |
| Like and share | `PUT` `DELETE /posts/{id}/like`, `POST /posts/{id}/share` |
| Comments | `GET` `POST /posts/{id}/comments`, `DELETE /comments/{id}` |

## Run it with Docker

This uses PostgreSQL. Fill in both secrets in `.env`, then:

```
docker compose up --build
docker compose exec api python -m app.seed
```

## Checks

```
uv run pytest
uv run ruff check .
uv run mypy
```

GitHub Actions runs these on every pull request, with the tests on both SQLite and PostgreSQL. It also checks that the migrations match the models.

## How it is organised

```
app/api/        URLs, inputs and outputs
app/services/   the rules: who may see, change or share what
app/models/     database tables
app/schemas.py  shapes of requests and responses
app/core/       settings, database, security, rate limiting
migrations/     database changes over time
tests/
```

## Design decisions

**One rule for privacy.** `visible_to()` in `services/users.py` decides who can see an account's posts. Every query that returns posts uses it, so a new endpoint can't quietly forget it. A hidden post returns the same 404 as a missing one.

**Sessions.** Access tokens last 15 minutes. The refresh token is in an `HttpOnly`, `SameSite=Strict` cookie, is stored only as a hash, and works once. If a used one comes back, that whole login is revoked, because the token may have been copied.

**Shares point at the original.** Sharing a share links to the first post, so they never nest. If the original is deleted or becomes private, the share stops showing it.

**Cursor paging.** Lists continue from the last id seen, so new posts arriving while someone scrolls don't cause repeats. The number of queries per page is fixed, and a test checks it.

**Uploads.** Images are checked by opening them, not by trusting the file name, then re-encoded. That removes hidden data such as the GPS position in phone photos.

## Before a public launch

- **HTTPS** is required, with `COOKIE_SECURE=true`. Put a reverse proxy such as nginx in front, have it cap request size, and set uvicorn's `--forwarded-allow-ips` to the proxy's address so rate limits see real visitors.
- **Photos from private accounts** have long random addresses, but anyone given the address can open the file. Use signed, expiring links.
- **Rate limits** are counted in memory. Move them to Redis before running more than one process.
- **Photo storage** is a local folder. Move it to object storage such as S3.
- **Accounts** need email verification, password reset and account deletion.
- **Safety** needs blocking, reporting and moderation.
