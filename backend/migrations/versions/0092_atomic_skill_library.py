"""新增原子技能库与标注原子动作关联表。

Revision ID: 0092
Revises: 0091
Create Date: 2026-12-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0092"
down_revision = "0091"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "atomic_skill_experts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("action_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("fps_min", sa.Float(), nullable=False),
        sa.Column("fps_max", sa.Float(), nullable=False),
        sa.Column(
            "fps_min_inclusive",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "fps_max_inclusive",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("expert_key", sa.String(length=128), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("extension_config", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id",
            "action_id",
            "version",
            name="uq_atomic_skill_project_action_version",
        ),
    )
    op.create_index(
        "ix_atomic_skill_experts_project_id",
        "atomic_skill_experts",
        ["project_id"],
    )
    op.create_index(
        "ix_atomic_skill_experts_project_enabled",
        "atomic_skill_experts",
        ["project_id", "enabled"],
    )
    op.create_index(
        "ix_atomic_skill_experts_project_expert",
        "atomic_skill_experts",
        ["project_id", "expert_key"],
    )

    op.create_table(
        "annotation_atomic_actions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("skill_id", sa.Uuid(), nullable=False),
        sa.Column("action_id", sa.String(length=128), nullable=False),
        sa.Column("skill_version", sa.Integer(), nullable=False),
        sa.Column("fps_min", sa.Float(), nullable=False),
        sa.Column("fps_max", sa.Float(), nullable=False),
        sa.Column(
            "fps_min_inclusive",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "fps_max_inclusive",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("match_level", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["atomic_skill_experts.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_annotation_atomic_actions_project_id",
        "annotation_atomic_actions",
        ["project_id"],
    )
    op.create_index(
        "ix_annotation_atomic_actions_target",
        "annotation_atomic_actions",
        ["project_id", "target_type", "target_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_annotation_atomic_actions_target", table_name="annotation_atomic_actions")
    op.drop_index("ix_annotation_atomic_actions_project_id", table_name="annotation_atomic_actions")
    op.drop_table("annotation_atomic_actions")

    op.drop_index("ix_atomic_skill_experts_project_expert", table_name="atomic_skill_experts")
    op.drop_index("ix_atomic_skill_experts_project_enabled", table_name="atomic_skill_experts")
    op.drop_index("ix_atomic_skill_experts_project_id", table_name="atomic_skill_experts")
    op.drop_table("atomic_skill_experts")
