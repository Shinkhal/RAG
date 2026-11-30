import asyncio
import hashlib
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.clients.redis_cache import redis_cache
from app.config.env_config import get_settings
from app.db import get_session
from app.db.models import Account, LoginSession, PasswordResetToken
from app.schemas.profile import ProfilePreferences
from app.services.email import send_password_reset_email, send_welcome_email
from app.services.preferences import current_preferences
from app.utils.logger import logger
from app.utils.passwords import PASSWORD_MAX_LENGTH, password_policy_error

router = APIRouter()
SESSION_AGE = timedelta(days=7)
RESET_TOKEN_AGE = timedelta(minutes=30)
RESET_EMAIL_COOLDOWN_SECONDS = 300
HASH_ITERATIONS = 600_000
DUMMY_HASH = f"pbkdf2_sha256${HASH_ITERATIONS}${'00' * 16}${'00' * 32}"


class LoginCredentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)


class SignupCredentials(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)


class AccountResponse(BaseModel):
    id: str
    first_name: str
    last_name: str
    email: str
    created_at: datetime
    preferences: ProfilePreferences


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class ProfileUpdateRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)
    new_password: str = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)


class MessageResponse(BaseModel):
    message: str


def protect_mutation(request: Request) -> None:
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if request.headers.get("X-RAG-Request") != "1":
            raise HTTPException(403, "Missing request header")


def _cookie_name() -> str:
    return "__Host-rag_session" if get_settings().is_production else "rag_session"


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, HASH_ITERATIONS).hex()
    return f"pbkdf2_sha256${HASH_ITERATIONS}${salt.hex()}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations_str, salt_hex, expected_hex = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_str)
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    actual_hex = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations).hex()
    return secrets.compare_digest(actual_hex, expected_hex)


def _to_account_response(account: Account) -> AccountResponse:
    return AccountResponse(
        id=account.id,
        first_name=account.first_name,
        last_name=account.last_name,
        email=account.email,
        created_at=account.created_at,
        preferences=current_preferences(account),
    )


async def current_account(request: Request, db: AsyncSession = Depends(get_session)) -> Account:
    protect_mutation(request)
    token = request.cookies.get(_cookie_name(), "")
    if len(token) == 43:
        account = await db.scalar(
            select(Account)
            .join(LoginSession, Account.id == LoginSession.account_id)
            .where(
                LoginSession.token_hash == _token_hash(token),
                LoginSession.expires_at > datetime.now(UTC),
                Account.is_active.is_(True),
            )
        )
        if account:
            return account
    raise HTTPException(401, "Sign in to continue")


async def current_user_id(account: Account = Depends(current_account)) -> str:
    return account.id


async def _start_session(
    db: AsyncSession, account: Account, request: Request, response: Response, *, commit: bool = True
) -> AccountResponse:
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    prior_token = request.cookies.get(_cookie_name(), "")
    await db.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
    if len(prior_token) == 43:
        await db.execute(
            delete(LoginSession).where(LoginSession.token_hash == _token_hash(prior_token))
        )
    account.last_login_at = now
    db.add(
        LoginSession(
            token_hash=_token_hash(token), account_id=account.id, expires_at=now + SESSION_AGE
        )
    )
    if commit:
        await db.commit()
    response.set_cookie(
        _cookie_name(),
        token,
        max_age=int(SESSION_AGE.total_seconds()),
        secure=get_settings().is_production,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return _to_account_response(account)


@router.post("/signup", status_code=201, dependencies=[Depends(protect_mutation)])
async def signup(
    data: SignupCredentials,
    background_tasks: BackgroundTasks,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_session),
) -> AccountResponse:
    first_name = data.first_name.strip()
    last_name = data.last_name.strip()
    if not first_name or not last_name:
        raise HTTPException(422, "Enter your first and last name")

    email = data.email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(422, "Enter a valid email address")
    password_error = password_policy_error(data.password)
    if password_error:
        raise HTTPException(422, password_error)

    account = Account(
        id=str(uuid.uuid4()),
        first_name=first_name,
        last_name=last_name,
        email=email,
        password_hash=await run_in_threadpool(_hash_password, data.password),
    )
    db.add(account)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "An account already uses that email address") from exc
    result = await _start_session(db, account, request, response)
    background_tasks.add_task(
        _deliver_welcome_email, account.email, account.first_name,
        get_settings().frontend_url,
    )
    return result


@router.post("/login", dependencies=[Depends(protect_mutation)])
async def login(
    data: LoginCredentials,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_session),
) -> AccountResponse:
    account = await db.scalar(select(Account).where(Account.email == data.email.strip().lower()))
    stored_hash = account.password_hash if account else DUMMY_HASH
    valid = await run_in_threadpool(_verify_password, data.password, stored_hash)
    if not valid or account is None or not account.is_active:
        raise HTTPException(401, "Incorrect email or password")
    return await _start_session(db, account, request, response)


@router.get("/me")
async def me(response: Response, account: Account = Depends(current_account)) -> AccountResponse:
    response.headers["Cache-Control"] = "no-store"
    return _to_account_response(account)


@router.patch("/profile", dependencies=[Depends(protect_mutation)])
async def update_profile(
    data: ProfileUpdateRequest,
    account: Account = Depends(current_account),
    db: AsyncSession = Depends(get_session),
) -> AccountResponse:
    first_name = data.first_name.strip()
    last_name = data.last_name.strip()
    if not first_name or not last_name:
        raise HTTPException(422, "Enter your first and last name")

    account.first_name = first_name
    account.last_name = last_name
    await db.commit()
    return _to_account_response(account)


@router.post("/change-password", dependencies=[Depends(protect_mutation)])
async def change_password(
    data: PasswordChangeRequest,
    request: Request,
    response: Response,
    account: Account = Depends(current_account),
    db: AsyncSession = Depends(get_session),
) -> AccountResponse:
    valid = await run_in_threadpool(_verify_password, data.current_password, account.password_hash)
    if not valid:
        raise HTTPException(400, "Your current password is incorrect")
    password_error = password_policy_error(data.new_password)
    if password_error:
        raise HTTPException(422, password_error)
    if data.current_password == data.new_password:
        raise HTTPException(422, "Choose a password different from your current one")

    account.password_hash = await run_in_threadpool(_hash_password, data.new_password)
    await db.execute(delete(PasswordResetToken).where(PasswordResetToken.account_id == account.id))
    # Sign out every other device, then re-issue the current session.
    await db.execute(delete(LoginSession).where(LoginSession.account_id == account.id))
    result = await _start_session(db, account, request, response, commit=False)
    await db.commit()
    return result


@router.post("/logout", status_code=204, dependencies=[Depends(protect_mutation)])
async def logout(
    request: Request, response: Response, db: AsyncSession = Depends(get_session)
) -> None:
    token = request.cookies.get(_cookie_name(), "")
    if len(token) == 43:
        await db.execute(delete(LoginSession).where(LoginSession.token_hash == _token_hash(token)))
        await db.commit()
    response.delete_cookie(
        _cookie_name(), secure=get_settings().is_production, httponly=True, samesite="lax"
    )


@router.post("/forgot-password", dependencies=[Depends(protect_mutation)])
async def forgot_password(
    data: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_session),
    background_tasks: BackgroundTasks = None,  # type: ignore[assignment]
) -> MessageResponse:
    email = data.email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(422, "Enter a valid email address")

    account = await db.scalar(
        select(Account).where(Account.email == email, Account.is_active.is_(True))
    )
    if account:
        now = datetime.now(UTC)
        try:
            allowed = await asyncio.wait_for(
                redis_cache.increment_rate_limit(
                    f"rate_limit:password-reset:{account.id}", 1, RESET_EMAIL_COOLDOWN_SECONDS
                ),
                timeout=1.0,
            )
        except Exception:
            logger.warning("Password reset cooldown backend unavailable", exc_info=True)
            allowed = True
        if allowed:
            await db.execute(
                delete(PasswordResetToken).where(
                    (PasswordResetToken.account_id == account.id)
                    | (PasswordResetToken.expires_at <= now)
                )
            )
            raw_token = secrets.token_urlsafe(32)
            db.add(
                PasswordResetToken(
                    token_hash=_token_hash(raw_token),
                    account_id=account.id,
                    expires_at=now + RESET_TOKEN_AGE,
                )
            )
            await db.commit()
            reset_url = f"{get_settings().frontend_url}/reset-password?token={quote(raw_token)}"
            (background_tasks or BackgroundTasks()).add_task(
                _deliver_password_reset_email,
                account.email,
                account.first_name,
                reset_url,
            )

    return MessageResponse(
        message="If an account exists for that email, a password reset link has been sent."
    )


@router.post("/reset-password", dependencies=[Depends(protect_mutation)])
async def reset_password(
    data: ResetPasswordRequest,
    db: AsyncSession = Depends(get_session),
) -> MessageResponse:
    password_error = password_policy_error(data.password)
    if password_error:
        raise HTTPException(422, password_error)

    now = datetime.now(UTC)
    claimed = await db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.token_hash == _token_hash(data.token.strip()),
            PasswordResetToken.expires_at > now,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
        .returning(PasswordResetToken.account_id)
    )
    account_id = claimed.scalar_one_or_none()
    if not account_id:
        raise HTTPException(400, "This reset link is invalid or has expired")

    account = await db.scalar(
        select(Account).where(Account.id == account_id, Account.is_active.is_(True))
    )
    if not account:
        raise HTTPException(400, "This reset link is invalid or has expired")

    account.password_hash = await run_in_threadpool(_hash_password, data.password)
    await db.execute(delete(PasswordResetToken).where(PasswordResetToken.account_id == account.id))
    await db.execute(delete(LoginSession).where(LoginSession.account_id == account.id))
    await db.commit()

    return MessageResponse(message="Your password has been reset. You can now sign in.")


async def _deliver_password_reset_email(to_email: str, first_name: str, reset_url: str) -> None:
    try:
        await send_password_reset_email(
            to_email=to_email,
            first_name=first_name,
            reset_url=reset_url,
            expires_minutes=int(RESET_TOKEN_AGE.total_seconds() // 60),
        )
    except Exception:
        logger.exception("Failed to send password reset email")


async def _deliver_welcome_email(to_email: str, first_name: str, workspace_url: str) -> None:
    try:
        await send_welcome_email(to_email, first_name, workspace_url)
    except Exception:
        logger.exception("Failed to send welcome email")
