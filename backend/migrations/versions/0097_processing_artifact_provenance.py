"""为 ProcessingArtifact 持久化真实 provenance。

Revision ID: 0097
Revises: 0096

只新增 JSON/JSONB 列并为历史行提供空对象默认值；不按 object_key、RawAsset
顺序或其它启发式回填 provenance。回滚前若已有非空 provenance，拒绝删列，
避免静默丢失真实 demo 绑定前置事实。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0097"
down_revision = "0096"
branch_labels = None
depends_on = None

_TABLE = "processing_artifacts"
_COLUMN = "provenance"


def upgrade() -> None:
    """新增非空 JSON/JSONB provenance 列，历史行使用空对象默认值。"""
    op.add_column(
        _TABLE,
        sa.Column(
            _COLUMN,
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )


def downgrade() -> None:
    """仅在没有真实 provenance 时删列，保留数据风险而不静默丢失。"""
    connection = op.get_bind()
    populated = connection.execute(
        sa.text(
            f"SELECT COUNT(*) FROM {_TABLE} "  # noqa: S608 - 表名为模块常量
            f"WHERE {_COLUMN} IS NOT NULL AND {_COLUMN} <> '{{}}'"
        )
    ).scalar_one()
    if populated:
        raise RuntimeError(
            f"{_TABLE}.{_COLUMN} 已有 {populated} 条非空 provenance，"
            "回滚会丢失真实血缘事实，拒绝删列"
        )
    op.drop_column(_TABLE, _COLUMN)
