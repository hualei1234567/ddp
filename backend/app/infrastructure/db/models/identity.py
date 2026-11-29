"""身份与项目隔离相关 ORM 模型。

阶段 0 建立项目、用户、项目成员三张基础表；阶段 8 为项目管理补齐
``projects.description`` / ``status`` / ``version``（迁移 0046），
其余列与 0002 保持一致。
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.identity.models import ProjectRole
from app.domain.identity.projects import (
    PROJECT_DESCRIPTION_MAX_LENGTH,
    ProjectStatus,
)
from app.infrastructure.db.base import Base

_ROLE_VALUES = ", ".join(repr(role.value) for role in ProjectRole)
ROLE_CHECK = f"role IN ({_ROLE_VALUES})"
_STATUS_VALUES = ", ".join(repr(status.value) for status in ProjectStatus)
PROJECT_STATUS_CHECK = f"status IN ({_STATUS_VALUES})"


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(
        String(PROJECT_DESCRIPTION_MAX_LENGTH),
        nullable=True,
    )
    # 状态用 CHECK 约束兜底：应用层已拒绝非法值，数据库不能成为绕过点。
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'ACTIVE'"),
    )
    # 乐观锁版本：PATCH 需要 If-Match，与服务端其它可改资源同一口径。
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    __table_args__ = (
        UniqueConstraint("code", name="uq_projects_code"),
        CheckConstraint(PROJECT_STATUS_CHECK, name="status_allowed"),
        CheckConstraint("version >= 1", name="version_positive"),
        # 列表按 (status, code) 键集分页；没有这个索引时归档过滤会退化为全表扫描。
        Index("ix_projects_status_code", "status", "code"),
    )


USER_STATUS_VALUES = ("ACTIVE", "DISABLED")
PLATFORM_ROLE_VALUES = ("member", "admin")
PLATFORM_ROLE_CHECK = "platform_role IN ({})".format(
    ", ".join(repr(v) for v in PLATFORM_ROLE_VALUES)
)
USER_STATUS_CHECK = "status IN ({})".format(", ".join(repr(v) for v in USER_STATUS_VALUES))


class User(Base):
    """账号目录。

    迁移 0089 之前只有 ``display_name``（外部签发令牌的历史用户）；
    邮箱与密码哈希**可空**，保证既有账号不被强制改写，但只有同时具备两者的
    账号才能走密码登录（见 ``UserAccount.can_password_login``）。
    """

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # 平台角色落库（此前只存在于 JWT 声明，无法在系统内授予/撤销）。
    platform_role: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'member'"),
    )
    # 邮箱全局唯一；NULL 表示历史账号，不参与密码登录，允许多行为 NULL。
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    # scrypt 编码串（含算法参数与盐），长度上限 512。
    password_hash: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'ACTIVE'"),
    )
    # 账号级登录节流：多副本部署时内存计数不可靠，必须落库。
    failed_login_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # 管理员修改账号时的乐观锁版本（对应 If-Match）。
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        CheckConstraint(USER_STATUS_CHECK, name="status_allowed"),
        CheckConstraint(PLATFORM_ROLE_CHECK, name="platform_role_allowed"),
        CheckConstraint("failed_login_attempts >= 0", name="failed_attempts_non_negative"),
        CheckConstraint("version >= 1", name="version_positive"),
    )


class ProjectMember(Base):
    __tablename__ = "project_members"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_project_members_project_id"),
        CheckConstraint(ROLE_CHECK, name="role_allowed"),
        Index("ix_project_members_user_id", "user_id"),
    )


class AuthRefreshToken(Base):
    """刷新令牌（只存 SHA-256 摘要）。

    轮换与复用检测：每次刷新都新建一行并把旧行标记 ``revoked_at`` /
    ``replaced_by_id``；已吊销令牌再次出现即视为疑似窃取，按 ``family_id``
    整族吊销。``family_id`` 在首次签发时等于 ``id``。
    """

    __tablename__ = "auth_refresh_tokens"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    family_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("auth_refresh_tokens.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_auth_refresh_tokens_token_hash"),
        Index("ix_auth_refresh_tokens_user_id", "user_id"),
        Index("ix_auth_refresh_tokens_family_id", "family_id"),
        Index("ix_auth_refresh_tokens_expires_at", "expires_at"),
    )
