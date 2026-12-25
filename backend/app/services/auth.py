"""Accounts, sign-in and sessions. The only code that connects as nexus_auth."""

import hmac
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    AuthenticationError,
    ConflictError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
)
from app.db.database import Database, set_context
from app.models import Membership, Organization, RefreshToken, User, UserSession
from app.models.base import now
from app.security import passwords, tokens
from app.security.principal import Caller, Principal, Role
from app.services import audit, rate_limit

WRONG_CREDENTIALS = "Email or password is incorrect."


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    refresh_token: str
    csrf_token: str
    expires_in: int
    refresh_max_age: int


def check_new_password(password: str, email: str, field: str = "password") -> None:
    if problem := passwords.problem_with(password, email):
        raise InvalidInputError(
            "The request is not valid.", [{"field": f"body.{field}", "message": problem}]
        )


def _new_account(
    session: Session, email: str, password_hash: str, organization_id: UUID, role: Role
) -> UUID:
    user = User(email=email, password_hash=password_hash)
    session.add(user)
    session.flush()
    session.add(Membership(user_id=user.id, organization_id=organization_id, role=role.stored))
    return user.id


def register(
    database: Database, organization_name: str, email: str, password: str, caller: Caller
) -> tuple[UUID, UUID]:
    """Create an organization and its first admin. Returns (user_id, organization_id)."""
    check_new_password(password, email)
    rate_limit.reserve(database, "register", email, caller)
    password_hash = passwords.hash_password(password)
    organization_id = uuid4()
    try:
        with database.auth() as session:
            set_context(session, organization_id=organization_id)
            session.add(Organization(id=organization_id, name=organization_name))
            session.flush()
            user_id = _new_account(session, email, password_hash, organization_id, Role.ADMIN)
            audit.record(
                session,
                "organization.registered",
                organization_id=organization_id,
                actor_user_id=user_id,
                session_id=None,
                caller=caller,
                target_type="organization",
                target_id=organization_id,
            )
    except IntegrityError:
        raise ConflictError("An account cannot be created with these details.") from None
    return user_id, organization_id


def add_member_account(
    database: Database, admin: Principal, email: str, password: str, role: Role
) -> UUID:
    """A new user inside the admin's organization. The caller has checked the admin role."""
    check_new_password(password, email)
    password_hash = passwords.hash_password(password)
    try:
        with database.auth() as session:
            set_context(session, organization_id=admin.organization_id)
            user_id = _new_account(session, email, password_hash, admin.organization_id, role)
            audit.record(
                session,
                "member.added",
                organization_id=admin.organization_id,
                actor_user_id=admin.user_id,
                session_id=admin.session_id,
                caller=admin.caller,
                target_type="user",
                target_id=user_id,
                details={"role": role.stored},
            )
    except IntegrityError:
        raise ConflictError("This email address cannot be added.") from None
    return user_id


def _issue(
    session: Session, settings: Settings, login: UserSession, csrf_token: str
) -> IssuedTokens:
    refresh_token = tokens.new_secret_token()
    expires_at = min(now() + timedelta(days=settings.refresh_idle_days), login.absolute_expires_at)
    session.add(
        RefreshToken(
            session_id=login.id,
            token_hash=tokens.fingerprint(refresh_token),
            expires_at=expires_at,
        )
    )
    access_token = tokens.create_access_token(
        login.user_id,
        login.id,
        settings.jwt_secret.get_secret_value(),
        settings.access_token_minutes,
    )
    return IssuedTokens(
        access_token=access_token,
        refresh_token=refresh_token,
        csrf_token=csrf_token,
        expires_in=settings.access_token_minutes * 60,
        refresh_max_age=int((expires_at - now()).total_seconds()),
    )


def login(
    database: Database, settings: Settings, email: str, password: str, caller: Caller
) -> IssuedTokens:
    attempt = rate_limit.reserve(database, "login", email, caller)

    with database.auth() as session:
        user = session.scalar(select(User).where(User.email == email))
    stored = user.password_hash if user and user.disabled_at is None else None
    matched = passwords.verify_password(stored, password)

    membership = None
    if matched:
        with database.auth() as session:
            set_context(session, user_id=user.id)
            membership = session.scalar(
                select(Membership)
                .where(Membership.user_id == user.id)
                .order_by(Membership.created_at)
                .limit(1)
            )
    if membership is None:
        with database.auth() as session:
            audit.security_event(
                session, "auth.login_failed", caller, user_id=user.id if user else None
            )
        # Same answer for unknown email, wrong password and no access
        raise AuthenticationError(WRONG_CREDENTIALS)

    rate_limit.succeeded(database, attempt)
    csrf_token = tokens.new_secret_token()
    with database.auth() as session:
        set_context(session, organization_id=membership.organization_id, user_id=user.id)
        if passwords.needs_rehash(user.password_hash):
            session.execute(
                update(User)
                .where(User.id == user.id)
                .values(password_hash=passwords.hash_password(password))
            )
        login_session = UserSession(
            user_id=user.id,
            active_organization_id=membership.organization_id,
            csrf_token_hash=tokens.fingerprint(csrf_token),
            absolute_expires_at=now() + timedelta(days=settings.session_max_days),
            created_ip=caller.ip,
            user_agent=caller.user_agent,
        )
        session.add(login_session)
        session.flush()
        issued = _issue(session, settings, login_session, csrf_token)
        audit.record(
            session,
            "auth.login",
            organization_id=membership.organization_id,
            actor_user_id=user.id,
            session_id=login_session.id,
            caller=caller,
        )
    return issued


def _active_membership(session: Session, login_session: UserSession) -> Membership | None:
    """The membership behind a session, or None if the session may no longer be used."""
    if login_session.revoked_at or login_session.absolute_expires_at <= now():
        return None
    user = session.get(User, login_session.user_id)
    if user is None or user.disabled_at:
        return None
    organization_id = login_session.active_organization_id
    set_context(session, organization_id=organization_id, user_id=user.id)
    return session.get(Membership, (user.id, organization_id))


def authenticate(
    database: Database, settings: Settings, access_token: str, caller: Caller
) -> Principal:
    """Check the token, then check that the session and membership still exist."""
    user_id, session_id = tokens.read_access_token(
        access_token, settings.jwt_secret.get_secret_value()
    )
    with database.auth() as session:
        login_session = session.get(UserSession, session_id)
        if login_session is None or login_session.user_id != user_id:
            raise AuthenticationError(tokens.NOT_AUTHENTICATED)
        membership = _active_membership(session, login_session)
        if membership is None:
            raise AuthenticationError(tokens.NOT_AUTHENTICATED)
        email = session.get(User, user_id).email
    return Principal(
        user_id=user_id,
        organization_id=membership.organization_id,
        session_id=session_id,
        role=Role.from_stored(membership.role),
        email=email,
        caller=caller,
    )


def _find_refresh(
    session: Session, refresh_token: str | None, csrf_token: str | None
) -> tuple[RefreshToken, UserSession]:
    row = session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == tokens.fingerprint(refresh_token or ""))
        # Two requests with one token are handled one after the other
        .with_for_update()
    )
    if row is None:
        raise AuthenticationError(tokens.NOT_AUTHENTICATED)
    login_session = session.get(UserSession, row.session_id)
    if not hmac.compare_digest(tokens.fingerprint(csrf_token or ""), login_session.csrf_token_hash):
        raise ForbiddenError("The CSRF token is missing or wrong.")
    return row, login_session


def refresh(
    database: Database,
    settings: Settings,
    refresh_token: str | None,
    csrf_token: str | None,
    caller: Caller,
) -> IssuedTokens:
    """Exchange a refresh token for a new pair. Each token works once."""
    issued = None
    with database.auth() as session:
        row, login_session = _find_refresh(session, refresh_token, csrf_token)
        if row.used_at is not None:
            # Someone holds a copy of an old token: end the whole session
            login_session.revoked_at = login_session.revoked_at or now()
            audit.security_event(
                session,
                "auth.refresh_reuse",
                caller,
                user_id=login_session.user_id,
                session_id=login_session.id,
            )
        elif row.expires_at > now() and _active_membership(session, login_session):
            row.used_at = now()
            issued = _issue(session, settings, login_session, csrf_token)
    # Raised after the transaction, so that the revocation above is kept
    if issued is None:
        raise AuthenticationError(tokens.NOT_AUTHENTICATED)
    return issued


def logout(
    database: Database, refresh_token: str | None, csrf_token: str | None, caller: Caller
) -> None:
    with database.auth() as session:
        _, login_session = _find_refresh(session, refresh_token, csrf_token)
        if login_session.revoked_at is None:
            login_session.revoked_at = now()
            organization_id = login_session.active_organization_id
            set_context(session, organization_id=organization_id)
            audit.record(
                session,
                "auth.logout",
                organization_id=organization_id,
                actor_user_id=login_session.user_id,
                session_id=login_session.id,
                caller=caller,
            )


def list_sessions(database: Database, who: Principal) -> list[UserSession]:
    with database.auth() as session:
        return list(
            session.scalars(
                select(UserSession)
                .where(
                    UserSession.user_id == who.user_id,
                    UserSession.revoked_at.is_(None),
                    UserSession.absolute_expires_at > now(),
                )
                .order_by(UserSession.created_at.desc())
            )
        )


def revoke_session(database: Database, who: Principal, session_id: UUID) -> None:
    with database.auth() as session:
        login_session = session.get(UserSession, session_id)
        # Someone else's session does not exist as far as this user can tell
        if login_session is None or login_session.user_id != who.user_id:
            raise NotFoundError("Session not found.")
        login_session.revoked_at = login_session.revoked_at or now()
        set_context(session, organization_id=who.organization_id)
        audit.record(
            session,
            "session.revoked",
            organization_id=who.organization_id,
            actor_user_id=who.user_id,
            session_id=who.session_id,
            caller=who.caller,
            target_type="session",
            target_id=session_id,
        )


def confirm_password(database: Database, who: Principal, password: str, field: str) -> None:
    """Ask again before something that cannot be undone. Guessing is rate limited."""
    attempt = rate_limit.reserve(database, "password", who.email, who.caller)
    with database.auth() as session:
        stored = session.get(User, who.user_id).password_hash
    if not passwords.verify_password(stored, password):
        with database.auth() as session:
            audit.security_event(
                session, "auth.password_check_failed", who.caller, user_id=who.user_id
            )
        raise InvalidInputError(
            "The request is not valid.",
            [{"field": f"body.{field}", "message": "The current password is wrong."}],
        )
    rate_limit.succeeded(database, attempt)


def change_password(database: Database, who: Principal, current: str, new: str) -> None:
    """Also signs out every other device."""
    check_new_password(new, who.email, field="new_password")
    confirm_password(database, who, current, "current_password")
    new_hash = passwords.hash_password(new)
    with database.auth() as session:
        set_context(session, organization_id=who.organization_id)
        session.execute(update(User).where(User.id == who.user_id).values(password_hash=new_hash))
        session.execute(
            update(UserSession)
            .where(
                UserSession.user_id == who.user_id,
                UserSession.id != who.session_id,
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=now())
        )
        audit.record(
            session,
            "auth.password_changed",
            organization_id=who.organization_id,
            actor_user_id=who.user_id,
            session_id=who.session_id,
            caller=who.caller,
        )
