"""持久化 ExportJob 的服务端 loadable_scope 结果快照。

Revision ID: 0098
Revises: 0097

历史任务统一默认为 METADATA_ONLY；本迁移不回填 FRAMES，也不接受客户端值。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0098"
down_revision = "0097"
branch_labels = None
depends_on = None

_TABLE = "export_jobs"
_COLUMN = "loadable_scope"
_DEFAULT = "METADATA_ONLY"


def _has_column(connection: sa.Connection) -> bool:
    return _COLUMN in {item["name"] for item in sa.inspect(connection).get_columns(_TABLE)}


def _loadable_scope_check_name(connection: sa.Connection) -> str | None:
    for item in sa.inspect(connection).get_check_constraints(_TABLE):
        name = item.get("name")
        sqltext = str(item.get("sqltext") or "")
        if name == "loadable_scope_allowed" or "loadable_scope" in sqltext:
            return name or "loadable_scope_allowed"
    return None


def upgrade() -> None:
    """新增非空 scope 快照列，旧行使用兼容默认值。"""
    connection = op.get_bind()
    if not _has_column(connection):
        op.add_column(
            _TABLE,
            sa.Column(
                _COLUMN,
                sa.String(length=16),
                nullable=False,
                server_default=sa.text(f"'{_DEFAULT}'"),
            ),
        )
    if _loadable_scope_check_name(connection) is None:
        if connection.dialect.name == "sqlite":
            with op.batch_alter_table(_TABLE, recreate="always") as batch:
                batch.create_check_constraint(
                    "loadable_scope_allowed",
                    "loadable_scope IN ('METADATA_ONLY', 'FRAMES')",
                )
        else:
            op.create_check_constraint(
                "loadable_scope_allowed",
                _TABLE,
                "loadable_scope IN ('METADATA_ONLY', 'FRAMES')",
            )


def downgrade() -> None:
    """若已有 FRAMES 事实则拒绝删列，避免静默丢失导出结论。"""
    connection = op.get_bind()
    promoted = 0
    if _has_column(connection):
        promoted = connection.execute(
            sa.text(
                f"SELECT COUNT(*) FROM {_TABLE} "  # noqa: S608 - 表名为模块常量
                f"WHERE {_COLUMN} <> '{_DEFAULT}'"
            )
        ).scalar_one()
    if promoted:
        raise RuntimeError(f"{_TABLE}.{_COLUMN} 已有 {promoted} 条非默认 scope，拒绝回滚以保留事实")
    constraint_name = _loadable_scope_check_name(connection)
    if connection.dialect.name == "sqlite":
        if constraint_name or _has_column(connection):
            with op.batch_alter_table(_TABLE, recreate="always") as batch:
                # SQLite batch 重建时必须显式移除检查约束；传逻辑名，避免把
                # Inspector 返回的已带前缀名称再次交给 naming convention。
                if constraint_name:
                    batch.drop_constraint("loadable_scope_allowed", type_="check")
                if _has_column(connection):
                    batch.drop_column(_COLUMN)
    else:
        if constraint_name:
            # 传逻辑名，让 SQLAlchemy naming convention 只生成一次物理名称。
            op.drop_constraint("loadable_scope_allowed", _TABLE, type_="check")
        if _has_column(connection):
            op.drop_column(_TABLE, _COLUMN)
