"""项目 Token 预算配置（迁移 0090，V61-019）。

Revision ID: 0090
Revises: 0089
Create Date: 2026-11-30

背景
----
预算判定（``domain/annotation/token_budget``）与只读端点早已就绪，但预算
只能每次查询时现传——**没有持久化配置就没有主动告警的触发点**：没人查询
就永远发现不了超限。本表把"项目愿意花多少"固化成配置，供巡检 Worker
周期性评估并投递告警。

设计
----
- ``project_id`` 唯一：预算是项目级经营决策，一个项目一行；
- 所有上限可空：``NULL`` = 该维度不设预算，与领域层 ``TokenBudgetPolicy``
  的 ``None`` 语义一一对应，**不用 0 冒充"不限"**；
- 金额 ``Numeric(14, 4)``：与台账 ``cost_estimate`` 同精度，比较时不漂移；
- ``warning_ratio`` 用 ``Numeric(4, 3)``（0.001–1.000），CHECK 兜底；
- ``last_alerted_window``：同一窗口只投递一次，避免每轮巡检刷屏。

回滚
----
``drop table`` 即可：本表只承载配置，不参与任何历史事实；删除后预算回到
"未配置"（``UNLIMITED``），不影响台账与既有告警。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0090"
down_revision = "0089"
branch_labels = None
depends_on = None

_TABLE = "project_token_budgets"
_UNIQUE_INDEX = "uq_project_token_budgets_project_id"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("daily_tokens", sa.Integer(), nullable=True),
        sa.Column("monthly_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("monthly_cost_usd", sa.Numeric(14, 4), nullable=True),
        sa.Column("total_cost_usd", sa.Numeric(14, 4), nullable=True),
        sa.Column(
            "warning_ratio",
            sa.Numeric(4, 3),
            nullable=False,
            server_default=sa.text("0.8"),
        ),
        sa.Column(
            "alert_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("last_alerted_window", sa.String(length=16), nullable=True),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=f"pk_{_TABLE}"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=f"fk_{_TABLE}_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "warning_ratio > 0 AND warning_ratio <= 1",
            name=f"ck_{_TABLE}_warning_ratio",
        ),
        sa.CheckConstraint(
            "daily_tokens IS NULL OR daily_tokens > 0",
            name=f"ck_{_TABLE}_daily_positive",
        ),
        sa.CheckConstraint(
            "monthly_tokens IS NULL OR monthly_tokens > 0",
            name=f"ck_{_TABLE}_monthly_positive",
        ),
        sa.CheckConstraint(
            "total_tokens IS NULL OR total_tokens > 0",
            name=f"ck_{_TABLE}_total_positive",
        ),
        sa.CheckConstraint("version >= 1", name=f"ck_{_TABLE}_version_positive"),
    )
    op.create_index(_UNIQUE_INDEX, _TABLE, ["project_id"], unique=True)


def downgrade() -> None:
    op.drop_index(_UNIQUE_INDEX, table_name=_TABLE)
    op.drop_table(_TABLE)
