from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from baseliner_server.db.models import OIDCIdentity, TenantMembership, User


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_or_create_user(
    db: Session,
    *,
    issuer: str,
    subject: str,
    email: str | None,
    display_name: str | None,
) -> User:
    """Lookup or provision a user for the given OIDC identity."""

    identity = db.scalar(
        select(OIDCIdentity).where(
            OIDCIdentity.issuer == issuer,
            OIDCIdentity.subject == subject,
        )
    )
    if identity is not None:
        user = identity.user
        user.last_seen_at = utcnow()
        if email:
            user.email = email
        if display_name:
            user.display_name = display_name
        db.add(user)
        return user

    user = User(
        id=uuid.uuid4(),
        email=email,
        display_name=display_name,
        created_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add(user)
    db.flush()

    identity = OIDCIdentity(
        id=uuid.uuid4(),
        user_id=user.id,
        issuer=issuer,
        subject=subject,
        email=email,
        created_at=utcnow(),
    )
    db.add(identity)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        # Race with a concurrent creator; fetch existing and return it.
        existing = db.scalar(
            select(OIDCIdentity).where(
                OIDCIdentity.issuer == issuer,
                OIDCIdentity.subject == subject,
            )
        )
        if existing is not None:
            return existing.user
        raise

    return user


def list_memberships(db: Session, user_id: uuid.UUID) -> list[TenantMembership]:
    return (
        db.scalars(
            select(TenantMembership)
            .where(TenantMembership.user_id == user_id)
            .order_by(TenantMembership.created_at)
        )
        .unique()
        .all()
    )


class MultipleUsersFound(Exception):
    pass


def find_user_by_email(db: Session, email: str) -> User | None:
    normalized = email.strip().lower()
    matches = db.scalars(
        select(User).where(func.lower(User.email) == normalized).order_by(User.created_at)
    ).all()

    if not matches:
        return None
    if len(matches) > 1:
        raise MultipleUsersFound(f"Multiple users found for email {email}")
    return matches[0]


def find_user_by_identity(db: Session, *, issuer: str, subject: str) -> User | None:
    identity = db.scalar(
        select(OIDCIdentity).where(OIDCIdentity.issuer == issuer, OIDCIdentity.subject == subject)
    )
    return identity.user if identity else None
