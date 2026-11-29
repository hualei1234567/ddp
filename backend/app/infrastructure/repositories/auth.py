"""账号凭据与刷新令牌的 SQLAlchemy 仓储。

约定（与 ``repositories/projects.py`` 一致）：
- 仓储只 ``flush``，事务提交由应用用例显式 ``commit``（``get_session`` 不自动提交）；
- 返回不可变 ``UserAccount`` / ``RefreshTokenRecord``，不把 ORM 实体泄给上层；
- 时间统一 UTC（PostgreSQL 用 ``timestamptz``，SQLite 用 ISO 字符串）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.application.identity.ports import (
    RefreshTokenRecord,
    UserAccount,
)
from app.core.errors import ConflictError, NotFoundError
from app.domain.identity.credentials import LoginThrottle
from app.domain.identity.models import PlatformRole
from app.infrastructure.db.models.identity import AuthRefreshToken, User


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _to_account(row: User) -> UserAccount:
    return UserAccount(
        user_id=row.id,
        display_name=row.display_name,
        platform_role=PlatformRole(row.platform_role),
        status=row.status,
        email=row.email,
        password_hash=row.password_hash,
        failed_login_attempts=row.failed_login_attempts,
        locked_until=_as_utc(row.locked_until),
        last_login_at=_as_utc(row.last_login_at),
        created_at=_as_utc(row.created_at) or datetime.now(UTC),
        updated_at=_as_utc(row.updated_at) or datetime.now(UTC),
        version=row.version,
    )


def _to_record(row: AuthRefreshToken) -> RefreshTokenRecord:
    return RefreshTokenRecord(
        token_id=row.id,
        user_id=row.user_id,
        token_hash=row.token_hash,
        family_id=row.family_id,
        expires_at=_as_utc(row.expires_at) or datetime.now(UTC),
        revoked_at=_as_utc(row.revoked_at),
        replaced_by_id=row.replaced_by_id,
        created_at=_as_utc(row.created_at) or datetime.now(UTC),
    )


class SqlCredentialRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def find_by_email(self, email: str) -> UserAccount | None:
        row = self._session.scalar(select(User).where(User.email == email))
        return _to_account(row) if row is not None else None

    def find_by_id(self, user_id: UUID) -> UserAccount | None:
        row = self._session.get(User, user_id)
        return _to_account(row) if row is not None else None

    def email_exists(self, email: str) -> bool:
        return self._session.scalar(select(User.id).where(User.email == email)) is not None

    def has_password_account(self) -> bool:
        return (
            self._session.scalar(select(User.id).where(User.password_hash.is_not(None)).limit(1))
            is not None
        )

    def count_active_admins(self) -> int:
        return int(
            self._session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.platform_role == PlatformRole.ADMIN.value, User.status == "ACTIVE")
            )
            or 0
        )

    def create_account(
        self,
        *,
        email: str,
        display_name: str,
        password_hash: str,
        platform_role: PlatformRole,
        now: datetime,
    ) -> UserAccount:
        row = User(
            id=uuid4(),
            display_name=display_name,
            email=email,
            password_hash=password_hash,
            platform_role=platform_role.value,
            status="ACTIVE",
            failed_login_attempts=0,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self._session.add(row)
        self._session.flush()
        return _to_account(row)

    def update_password_hash(self, user_id: UUID, password_hash: str, *, now: datetime) -> None:
        result = self._session.execute(
            update(User)
            .where(User.id == user_id)
            .values(
                password_hash=password_hash,
                updated_at=now,
                version=User.version + 1,
            )
        )
        if result.rowcount == 0:
            raise NotFoundError("用户不存在")
        self._session.flush()

    def record_login_success(self, user_id: UUID, *, now: datetime) -> None:
        self._session.execute(
            update(User)
            .where(User.id == user_id)
            .values(
                failed_login_attempts=0,
                locked_until=None,
                last_login_at=now,
                updated_at=now,
            )
        )
        self._session.flush()

    def record_login_failure(
        self,
        user_id: UUID,
        throttle: LoginThrottle,
        *,
        now: datetime,
    ) -> None:
        self._session.execute(
            update(User)
            .where(User.id == user_id)
            .values(
                failed_login_attempts=throttle.failed_attempts,
                locked_until=throttle.locked_until,
                updated_at=now,
            )
        )
        self._session.flush()

    def update_account(
        self,
        user_id: UUID,
        *,
        display_name: str | None,
        platform_role: PlatformRole | None,
        status: str | None,
        expected_version: int,
        now: datetime,
    ) -> UserAccount:
        row = self._session.get(User, user_id)
        if row is None:
            raise NotFoundError("用户不存在")
        if row.version != expected_version:
            raise ConflictError("账号已被其他人修改，请刷新后重试")
        if display_name is not None:
            row.display_name = display_name
        if platform_role is not None:
            row.platform_role = platform_role.value
        if status is not None:
            row.status = status
        row.version = expected_version + 1
        row.updated_at = now
        self._session.flush()
        return _to_account(row)

    def list_accounts(
        self,
        *,
        status: str | None,
        after_id: UUID | None,
        limit: int,
    ) -> list[UserAccount]:
        stmt = select(User)
        if status is not None:
            stmt = stmt.where(User.status == status)
        if after_id is not None:
            stmt = stmt.where(User.id > after_id)
        stmt = stmt.order_by(User.id).limit(limit)
        return [_to_account(row) for row in self._session.scalars(stmt)]


class SqlRefreshTokenRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, record: RefreshTokenRecord) -> None:
        self._session.add(
            AuthRefreshToken(
                id=record.token_id,
                user_id=record.user_id,
                token_hash=record.token_hash,
                family_id=record.family_id,
                expires_at=record.expires_at,
                revoked_at=record.revoked_at,
                replaced_by_id=record.replaced_by_id,
                created_at=record.created_at,
            )
        )
        self._session.flush()

    def find_by_hash(self, token_hash: str) -> RefreshTokenRecord | None:
        row = self._session.scalar(
            select(AuthRefreshToken).where(AuthRefreshToken.token_hash == token_hash)
        )
        return _to_record(row) if row is not None else None

    def revoke(
        self,
        token_id: UUID,
        *,
        replaced_by_id: UUID | None,
        now: datetime,
    ) -> None:
        self._session.execute(
            update(AuthRefreshToken)
            .where(AuthRefreshToken.id == token_id)
            .values(revoked_at=now, replaced_by_id=replaced_by_id)
        )
        self._session.flush()

    def revoke_family(self, family_id: UUID, *, now: datetime) -> None:
        self._session.execute(
            update(AuthRefreshToken)
            .where(
                AuthRefreshToken.family_id == family_id,
                AuthRefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        self._session.flush()

    def revoke_all_for_user(self, user_id: UUID, *, now: datetime) -> None:
        self._session.execute(
            update(AuthRefreshToken)
            .where(
                AuthRefreshToken.user_id == user_id,
                AuthRefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        self._session.flush()


class SqlUnitOfWork:
    """事务边界适配器：应用用例成功后显式提交。"""

    def __init__(self, session: Session) -> None:
        self._session = session

    def commit(self) -> None:
        self._session.commit()


__all__ = ["SqlCredentialRepository", "SqlRefreshTokenRepository", "SqlUnitOfWork"]
