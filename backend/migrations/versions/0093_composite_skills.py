"""新增组合原子技能（Composite Skill Graph）与步骤编排表。

Revision ID: 0093
Revises: 0092
Create Date: 2026-12-03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0093"
down_revision = "0092"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "composite_skills",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("composite_key", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("category", sa.String(length=64), nullable=False, server_default="通用任务"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("pre_condition", sa.Text(), nullable=False, server_default=""),
        sa.Column("post_condition", sa.Text(), nullable=False, server_default=""),
        sa.Column("extension_config", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id",
            "composite_key",
            "version",
            name="uq_composite_skill_project_key_version",
        ),
    )
    op.create_index("ix_composite_skills_project_id", "composite_skills", ["project_id"])
    op.create_index(
        "ix_composite_skills_project_enabled",
        "composite_skills",
        ["project_id", "enabled"],
    )

    op.create_table(
        "composite_skill_steps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("composite_skill_id", sa.Uuid(), nullable=False),
        sa.Column("step_order", sa.Integer(), nullable=False),
        sa.Column("atomic_skill_id", sa.Uuid(), nullable=False),
        sa.Column("execution_mode", sa.String(length=24), nullable=False, server_default="SEQ"),
        sa.Column("parallel_group", sa.String(length=64), nullable=True),
        sa.Column("optional", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("transition_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["composite_skill_id"],
            ["composite_skills.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["atomic_skill_id"],
            ["atomic_skill_experts.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_composite_skill_steps_composite_order",
        "composite_skill_steps",
        ["composite_skill_id", "step_order"],
    )


def downgrade() -> None:
    op.drop_index("ix_composite_skill_steps_composite_order", table_name="composite_skill_steps")
    op.drop_table("composite_skill_steps")
    op.drop_index("ix_composite_skills_project_enabled", table_name="composite_skills")
    op.drop_index("ix_composite_skills_project_id", table_name="composite_skills")
    op.drop_table("composite_skills")
