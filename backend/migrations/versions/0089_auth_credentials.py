"""账号密码凭据与刷新令牌（迁移 0089）。

Revision ID: 0089
Revises: 0088
Create Date: 2026-11-29

背景
----
在此之前的 DDP 只有"外部签发 Bearer JWT"一种登录方式：``users`` 表只有
``display_name``，没有任何凭据字段，用户必须每次粘贴令牌。本迁移把账号体系
补齐为可自助登录的完整实现：

- ``users`` 增加 ``email`` / ``password_hash`` / ``status`` /
  ``failed_login_attempts`` / ``locked_until`` / ``last_login_at`` / ``version``；
- 新建 ``auth_refresh_tokens`` 承载 30 天刷新令牌（只存 SHA-256 摘要）。

兼容与安全
----------
- 新增列**全部可空或带 server_default**：既有历史账号（外部签发）不受影响，
  只是没有邮箱/密码，不能走密码登录，仍可用原 Bearer JWT 访问；
- ``email`` 唯一约束允许多行 NULL（PostgreSQL 与 SQLite 语义一致）；
- ``status`` 用 CHECK 限定 ``ACTIVE`` / ``DISABLED``，未知状态不得入库；
- 刷新令牌行随用户删除级联清理（``ON DELETE CASCADE``），
  ``replaced_by_id`` 自引用用 ``SET NULL`` 避免删除链死锁。

双方言（MEM-INC-013）
--------------------
``ALTER TABLE ... ADD CONSTRAINT`` 在 SQLite 不支持，故用
``batch_alter_table(recreate="auto")``：SQLite 上重建表，PostgreSQL 上走原生
DDL（同 0049 先例）。CHECK/UNIQUE 约束名用 ``op.f()`` 全名包裹，避免 batch
再按命名约定拼前缀（0043 已实测过该差异）。

回滚
----
``downgrade`` 是 ``upgrade`` 的严格逆操作：先删 ``auth_refresh_tokens``
（含索引，随 drop table 回收），再在同一个 batch 里删除 users 的新增约束与列。
回滚**不丢历史业务数据**：新列都是本迁移引入，删除只失去凭据能力，
``machines``/``projects`` 等对 ``users.id`` 的引用原样保留。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0089"
down_revision = "0088"
branch_labels = None
depends_on = None

_USERS = "users"
_TOKENS = "auth_refresh_tokens"

_STATUS_CHECK = "ck_users_status_allowed"
_ROLE_CHECK = "ck_users_platform_role_allowed"
_FAILED_CHECK = "ck_users_failed_attempts_non_negative"
_VERSION_CHECK = "ck_users_version_positive"
_EMAIL_UNIQUE = "uq_users_email"
_TOKEN_HASH_UNIQUE = "uq_auth_refresh_tokens_token_hash"  # noqa: S105 - 约束名

_TOKEN_USER_INDEX = "ix_auth_refresh_tokens_user_id"  # noqa: S105 - 索引名
_TOKEN_FAMILY_INDEX = "ix_auth_refresh_tokens_family_id"  # noqa: S105 - 索引名
_TOKEN_EXPIRES_INDEX = "ix_auth_refresh_tokens_expires_at"  # noqa: S105 - 索引名


def upgrade() -> None:
    with op.batch_alter_table(_USERS, recreate="auto") as batch:
        batch.add_column(
            sa.Column(
                "platform_role",
                sa.String(length=16),
                nullable=False,
                server_default=sa.text("'member'"),
            )
        )
        batch.add_column(sa.Column("email", sa.String(length=254), nullable=True))
        batch.add_column(sa.Column("password_hash", sa.String(length=512), nullable=True))
        batch.add_column(
            sa.Column(
                "status",
                sa.String(length=16),
                nullable=False,
                server_default=sa.text("'ACTIVE'"),
            )
        )
        batch.add_column(
            sa.Column(
                "failed_login_attempts",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )
        batch.add_column(sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(
            sa.Column(
                "version",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("1"),
            )
        )
        batch.create_unique_constraint(op.f(_EMAIL_UNIQUE), ["email"])
        batch.create_check_constraint(op.f(_STATUS_CHECK), "status IN ('ACTIVE', 'DISABLED')")
        batch.create_check_constraint(op.f(_ROLE_CHECK), "platform_role IN ('member', 'admin')")
        batch.create_check_constraint(op.f(_FAILED_CHECK), "failed_login_attempts >= 0")
        batch.create_check_constraint(op.f(_VERSION_CHECK), "version >= 1")

    op.create_table(
        _TOKENS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=f"pk_{_TOKENS}"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            [f"{_USERS}.id"],
            name=f"fk_{_TOKENS}_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["replaced_by_id"],
            [f"{_TOKENS}.id"],
            name=f"fk_{_TOKENS}_replaced_by_id_self",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("token_hash", name=_TOKEN_HASH_UNIQUE),
    )
    op.create_index(_TOKEN_USER_INDEX, _TOKENS, ["user_id"])
    op.create_index(_TOKEN_FAMILY_INDEX, _TOKENS, ["family_id"])
    op.create_index(_TOKEN_EXPIRES_INDEX, _TOKENS, ["expires_at"])


def downgrade() -> None:
    op.drop_index(_TOKEN_EXPIRES_INDEX, table_name=_TOKENS)
    op.drop_index(_TOKEN_FAMILY_INDEX, table_name=_TOKENS)
    op.drop_index(_TOKEN_USER_INDEX, table_name=_TOKENS)
    op.drop_table(_TOKENS)

    with op.batch_alter_table(_USERS, recreate="auto") as batch:
        batch.drop_constraint(op.f(_VERSION_CHECK), type_="check")
        batch.drop_constraint(op.f(_FAILED_CHECK), type_="check")
        batch.drop_constraint(op.f(_ROLE_CHECK), type_="check")
        batch.drop_constraint(op.f(_STATUS_CHECK), type_="check")
        batch.drop_constraint(op.f(_EMAIL_UNIQUE), type_="unique")
        batch.drop_column("version")
        batch.drop_column("last_login_at")
        batch.drop_column("locked_until")
        batch.drop_column("failed_login_attempts")
        batch.drop_column("status")
        batch.drop_column("password_hash")
        batch.drop_column("email")
        batch.drop_column("platform_role")
