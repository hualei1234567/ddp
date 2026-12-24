"""新增 ProcessingArtifact 到 Episode 的项目内显式绑定表。

Revision ID: 0096
Revises: 0095

该迁移只新增空表与复合约束，不回填历史 ProcessingArtifact。绑定行是后续
导出选择 Episode 的权威来源，RawAsset 不参与猜测；没有绑定的历史产物继续
走旧的 METADATA_ONLY 兼容路径。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0096"
down_revision = "0095"
branch_labels = None
depends_on = None

_ARTIFACTS_TABLE = "processing_artifacts"
_REFS_TABLE = "processing_artifact_episode_refs"
_ARTIFACT_PROJECT_UNIQUE = "uq_processing_artifacts_project_id_id"
_REFS_ARTIFACT_INDEX = "ix_processing_artifact_episode_refs_project_artifact"
_REFS_EPISODE_INDEX = "ix_processing_artifact_episode_refs_project_episode"


def upgrade() -> None:
    """为复合 FK 补齐父表唯一键，然后建立空的绑定表。"""
    # SQLite 不支持直接 ADD CONSTRAINT；recreate=always 让同一份迁移在两库
    # 使用一致的表重建语义，且 processing_artifacts 的既有行会被原样复制。
    with op.batch_alter_table(_ARTIFACTS_TABLE, recreate="always") as batch:
        batch.create_unique_constraint(
            _ARTIFACT_PROJECT_UNIQUE,
            ["project_id", "id"],
        )

    op.create_table(
        _REFS_TABLE,
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("artifact_id", sa.Uuid(), nullable=False),
        sa.Column("episode_id", sa.Uuid(), nullable=False),
        sa.Column("episode_version", sa.Integer(), nullable=False),
        sa.Column("demo_index", sa.Integer(), nullable=False),
        sa.Column("episode_manifest_sha256", sa.String(length=71), nullable=False),
        sa.Column("binding_schema_version", sa.String(length=64), nullable=False),
        sa.Column("bound_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "bound_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "project_id",
            "artifact_id",
            "demo_index",
            name="pk_processing_artifact_episode_refs",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "artifact_id"],
            ["processing_artifacts.project_id", "processing_artifacts.id"],
            name="fk_processing_artifact_episode_refs_project_artifact",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "episode_id"],
            ["episodes.project_id", "episodes.id"],
            name="fk_processing_artifact_episode_refs_project_episode",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("demo_index >= 0", name="demo_index_non_negative"),
        sa.CheckConstraint("episode_version >= 1", name="episode_version_positive"),
        sa.CheckConstraint(
            "length(episode_manifest_sha256) = 71 "
            "AND substr(episode_manifest_sha256, 1, 7) = 'sha256:'",
            name="episode_manifest_sha256_format",
        ),
    )
    op.create_index(
        _REFS_ARTIFACT_INDEX,
        _REFS_TABLE,
        ["project_id", "artifact_id", "demo_index"],
        unique=False,
    )
    op.create_index(
        _REFS_EPISODE_INDEX,
        _REFS_TABLE,
        ["project_id", "episode_id", "episode_version", "artifact_id"],
        unique=False,
    )


def downgrade() -> None:
    """只在没有绑定行时回滚，避免静默丢弃权威绑定事实。"""
    connection = op.get_bind()
    bound_count = connection.execute(
        sa.text(f"SELECT COUNT(*) FROM {_REFS_TABLE}")  # noqa: S608 - 表名为模块常量
    ).scalar_one()
    if bound_count:
        raise RuntimeError(f"{_REFS_TABLE} 仍有 {bound_count} 条绑定，拒绝回滚以避免丢失权威事实")

    op.drop_index(_REFS_EPISODE_INDEX, table_name=_REFS_TABLE)
    op.drop_index(_REFS_ARTIFACT_INDEX, table_name=_REFS_TABLE)
    op.drop_table(_REFS_TABLE)

    # 与 upgrade 对称地用 batch 重建删除父表复合唯一键，兼容 SQLite/PG。
    with op.batch_alter_table(_ARTIFACTS_TABLE, recreate="always") as batch:
        batch.drop_constraint(_ARTIFACT_PROJECT_UNIQUE, type_="unique")
