"""Email + password authentication.

Passwords are hashed with bcrypt and never stored or logged in plain text. A
successful login starts a session: a random token goes to the browser
in an httpOnly cookie (JavaScript can't read it), and only a SHA-256 digest of
it is stored server side, so a leaked database does not leak live sessions.

There is no public signup: accounts are created by the team with
`python -m app.manage create-user` (see app/manage.py).

Storage follows the same convention as the RAG service: USE_MOCK_AUTH=true
(the default) keeps users in memory so the app runs with no database, and
USE_MOCK_AUTH=false stores them in Postgres.
"""

import asyncio
import hashlib
import os
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone

import bcrypt
import httpx
import sqlalchemy as sa
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

SESSION_COOKIE = "session"
SESSION_TTL = timedelta(days=7)

# bcrypt silently ignores everything after the 72nd byte, so two long passwords
# that share a 72-byte prefix would hash the same. We refuse such passwords
# instead of truncating them.
BCRYPT_MAX_BYTES = 72

# Cost factor: each +1 doubles the work an attacker needs per guess. 12 takes
# roughly a quarter of a second, which is invisible at login and painful to brute force.
BCRYPT_ROUNDS = int(os.getenv("AUTH_BCRYPT_ROUNDS", "12"))


class EmailTaken(Exception):
    pass


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    turnstile_token: str | None = Field(default=None, max_length=2048)


TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


async def _check_turnstile(token: str | None) -> None:
    secret = os.getenv("TURNSTILE_SECRET_KEY")
    if not secret:
        return
    if token:
        async with httpx.AsyncClient(timeout=10) as client:
            res = await client.post(
                TURNSTILE_VERIFY_URL, data={"secret": secret, "response": token}
            )
        if res.json().get("success"):
            return
    raise HTTPException(status_code=403, detail="Verification failed. Please try again.")


def _normalize_email(email: str) -> str:
    # Emails are case-insensitive in practice; lowercasing stops "A@x.edu" and
    # "a@x.edu" from becoming two accounts.
    return email.strip().lower()


def _hash_password(password: bytes) -> str:
    return bcrypt.hashpw(password, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode()


def _verify_password(password: bytes, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password, password_hash.encode())
    except ValueError:
        # Over-long input or a malformed stored hash: either way it can't match.
        return False


# A real hash of a throwaway value. Login checks against it when the email is
# unknown, so "no such user" costs the same time as "wrong password" and the
# response time can't be used to discover which emails have accounts.
_DUMMY_HASH = _hash_password(b"not-a-real-password")


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

_metadata = sa.MetaData()

users = sa.Table(
    "users",
    _metadata,
    sa.Column("id", sa.BigInteger, primary_key=True),
    sa.Column("email", sa.Text, nullable=False, unique=True),
    sa.Column("password_hash", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True)),
)

sessions = sa.Table(
    "sessions",
    _metadata,
    sa.Column("token_hash", sa.Text, primary_key=True),
    sa.Column("user_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
)


class MemoryStore:
    """Users and sessions in process memory. Everything is lost on restart."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._users: dict[str, tuple[int, str]] = {}  # email -> (id, password_hash)
        self._sessions: dict[str, tuple[int, datetime]] = {}  # digest -> (user_id, expires)

    def create_user(self, email: str, password_hash: str) -> int:
        with self._lock:
            if email in self._users:
                raise EmailTaken
            user_id = len(self._users) + 1
            self._users[email] = (user_id, password_hash)
            return user_id

    def get_user(self, email: str) -> tuple[int, str] | None:
        with self._lock:
            return self._users.get(email)

    def set_password(self, email: str, password_hash: str) -> bool:
        with self._lock:
            user = self._users.get(email)
            if user is None:
                return False
            self._users[email] = (user[0], password_hash)
            # A password change signs that account out everywhere.
            self._sessions = {d: s for d, s in self._sessions.items() if s[0] != user[0]}
            return True

    def list_users(self) -> list[str]:
        with self._lock:
            return list(self._users)

    def create_session(self, user_id: int, digest: str, expires: datetime) -> None:
        with self._lock:
            self._sessions[digest] = (user_id, expires)

    def email_for_session(self, digest: str) -> str | None:
        with self._lock:
            session = self._sessions.get(digest)
            if session is None or session[1] <= datetime.now(timezone.utc):
                return None
            for email, (user_id, _) in self._users.items():
                if user_id == session[0]:
                    return email
            return None

    def delete_session(self, digest: str) -> None:
        with self._lock:
            self._sessions.pop(digest, None)

    def close(self) -> None:
        pass


class PostgresStore:
    """Users and sessions in Postgres (schema "public" by default).

    The users table stores each account's email and bcrypt password hash."""

    def __init__(self, dsn: str, schema: str = "public") -> None:
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", schema):
            raise ValueError(f"invalid AUTH_DB_SCHEMA: {schema!r}")
        self._engine = sa.create_engine(
            make_url(dsn).set(drivername="postgresql+psycopg"),
            pool_size=4,
            pool_pre_ping=True,
            connect_args={"options": f"-c search_path={schema}"},
        )

    def create_user(self, email: str, password_hash: str) -> int:
        try:
            with self._engine.begin() as conn:
                return conn.execute(
                    sa.insert(users)
                    .values(email=email, password_hash=password_hash)
                    .returning(users.c.id)
                ).scalar_one()
        except IntegrityError:
            raise EmailTaken from None

    def get_user(self, email: str) -> tuple[int, str] | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                sa.select(users.c.id, users.c.password_hash).where(users.c.email == email)
            ).first()
        return (row[0], row[1]) if row else None

    def set_password(self, email: str, password_hash: str) -> bool:
        with self._engine.begin() as conn:
            user_id = conn.execute(
                sa.update(users)
                .where(users.c.email == email)
                .values(password_hash=password_hash)
                .returning(users.c.id)
            ).scalar()
            if user_id is None:
                return False
            # A password change signs that account out everywhere.
            conn.execute(sa.delete(sessions).where(sessions.c.user_id == user_id))
            return True

    def list_users(self) -> list[str]:
        with self._engine.connect() as conn:
            return list(conn.execute(sa.select(users.c.email).order_by(users.c.id)).scalars())

    def create_session(self, user_id: int, digest: str, expires: datetime) -> None:
        with self._engine.begin() as conn:
            # Housekeeping on write keeps the table small without a background job.
            conn.execute(sa.delete(sessions).where(sessions.c.expires_at <= sa.func.now()))
            conn.execute(
                sa.insert(sessions).values(token_hash=digest, user_id=user_id, expires_at=expires)
            )

    def email_for_session(self, digest: str) -> str | None:
        with self._engine.connect() as conn:
            return conn.execute(
                sa.select(users.c.email)
                .join(sessions, sessions.c.user_id == users.c.id)
                .where(sessions.c.token_hash == digest, sessions.c.expires_at > sa.func.now())
            ).scalar()

    def delete_session(self, digest: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(sa.delete(sessions).where(sessions.c.token_hash == digest))

    def close(self) -> None:
        self._engine.dispose()


_store: MemoryStore | PostgresStore | None = None


def _use_mock() -> bool:
    return os.getenv("USE_MOCK_AUTH", "true").lower() == "true"


def init_auth() -> None:
    global _store
    if _store is not None:
        return
    if _use_mock():
        _store = MemoryStore()
        # In-memory users vanish on every restart, so local development can seed
        # one account from .env (which is gitignored) instead of re-creating it.
        dev_email, dev_password = os.getenv("AUTH_DEV_EMAIL"), os.getenv("AUTH_DEV_PASSWORD")
        if dev_email and dev_password:
            create_account(dev_email, dev_password)
        return
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError("Set DATABASE_URL, or USE_MOCK_AUTH=true for in-memory auth")
    _store = PostgresStore(dsn, os.getenv("AUTH_DB_SCHEMA", "public"))


def close_auth() -> None:
    global _store
    if _store is not None:
        _store.close()
        _store = None


def _checked_credentials(email: str, password: str) -> tuple[str, bytes]:
    """Validate an email and password and return (normalized email, password bytes).
    Raises ValueError, which pydantic's ValidationError subclasses, on bad input."""
    creds = Credentials(email=email, password=password)
    encoded = creds.password.encode()
    if len(encoded) > BCRYPT_MAX_BYTES:
        raise ValueError("Password must be at most 72 bytes")
    return _normalize_email(creds.email), encoded


def create_account(email: str, password: str) -> str:
    """Create an account and return its normalized email. Raises EmailTaken."""
    normalized, encoded = _checked_credentials(email, password)
    _get_store().create_user(normalized, _hash_password(encoded))
    return normalized


def change_password(email: str, password: str) -> bool:
    """Set a new password. Returns False if no such account."""
    normalized, encoded = _checked_credentials(email, password)
    return _get_store().set_password(normalized, _hash_password(encoded))


def list_accounts() -> list[str]:
    return _get_store().list_users()


def _get_store() -> MemoryStore | PostgresStore:
    if _store is None:
        init_auth()
    return _store


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/api/auth", tags=["auth"])


async def _start_session(response: Response, user_id: int) -> None:
    token = secrets.token_urlsafe(32)  # 256 bits from the OS CSPRNG
    expires = datetime.now(timezone.utc) + SESSION_TTL
    await asyncio.to_thread(_get_store().create_session, user_id, _digest(token), expires)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True,
        # Lax: the cookie is not sent on cross-site POSTs, which blocks CSRF on
        # these JSON endpoints without needing a separate token.
        samesite="lax",
        # Browsers only send Secure cookies over HTTPS, so this stays off for
        # local http development. Set AUTH_COOKIE_SECURE=true once served over HTTPS.
        secure=os.getenv("AUTH_COOKIE_SECURE", "false").lower() == "true",
        path="/",
    )


async def current_user(session: str | None = Cookie(default=None)) -> str:
    """Dependency: the signed-in user's email, or a 401. Use it as
    `Depends(current_user)` on any endpoint that should require a login."""
    if not session:
        raise HTTPException(status_code=401, detail="Not signed in")
    email = await asyncio.to_thread(_get_store().email_for_session, _digest(session))
    if email is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    return email


@router.post("/login")
async def login(creds: Credentials, response: Response):
    # Checked before bcrypt runs, so scripted guesses can't also tie up the CPU.
    await _check_turnstile(creds.turnstile_token)
    email = _normalize_email(creds.email)
    user = await asyncio.to_thread(_get_store().get_user, email)
    # Always run one bcrypt comparison, even for unknown emails (see _DUMMY_HASH).
    stored_hash = user[1] if user else _DUMMY_HASH
    matches = await asyncio.to_thread(_verify_password, creds.password.encode(), stored_hash)
    if user is None or not matches:
        # One message for both cases, so the response never reveals which was wrong.
        raise HTTPException(status_code=401, detail="Invalid email or password")

    await _start_session(response, user[0])
    return {"user": {"email": email}}


@router.post("/logout", status_code=204)
async def logout(response: Response, session: str | None = Cookie(default=None)):
    if session:
        await asyncio.to_thread(_get_store().delete_session, _digest(session))
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me")
async def me(email: str = Depends(current_user)):
    return {"user": {"email": email}}
