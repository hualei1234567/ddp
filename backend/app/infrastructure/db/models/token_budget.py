"""项目 Token 预算配置 ORM（V61-019，迁移 0090）。

## 为什么需要持久化

预算判定（``domain/annotation/token_budget``）与只读端点早已存在，但预算
只能**每次查询时现传**——没有持久化配置就没有"主动告警"的触发点：没人查询
就永远不会发现超限。本表把"项目愿意花多少"固化成配置，巡检 Worker 据此
周期性评估并投递告警。

## 设计要点

- **一个项目一行**（``project_id`` 唯一）：预算是项目级经营决策，不存在
  多套并存；要改就改这一行（带乐观锁 ``version``）。
- 所有上限**可空**：``NULL`` 表示该维度不设预算，与领域层
  ``TokenBudgetPolicy`` 的 ``None`` 语义一一对应，不用 0 冒充"不限"。
- 金额用 ``Numeric(14, 4)``，与台账表 ``cost_estimate`` 同精度；用
  ``Decimal`` 而不是 float，避免比较时末位漂移。
- ``alert_enabled`` 单独开关：有些项目只想看报表不想收告警。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.base import Base


class ProjectTokenBudget(Base):
    __tablename__ = "project_token_budgets"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    #: 所有上限可空：NULL = 该维度不设预算（不是 0）。
    daily_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    monthly_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    monthly_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    total_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    #: 达到上限多少比例开始告警（(0, 1]）；与领域层默认值同源。
    warning_ratio: Mapped[Decimal] = mapped_column(
        Numeric(4, 3),
        nullable=False,
        server_default=text("0.8"),
    )
    #: 是否投递告警；关闭后仍可在报表里看到判定结论。
    alert_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("true"),
    )
    #: 告警去重窗口（例如 ``2026-11``）：同一窗口只投递一次，避免每轮巡检刷屏。
    last_alerted_window: Mapped[str | None] = mapped_column(nullable=True)
    #: 乐观锁版本（对应 ``If-Match``）。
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
    created_by: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    updated_by: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)

    __table_args__ = (
        # 一个项目一行：预算是项目级决策，不存在多套并存。
        Index("uq_project_token_budgets_project_id", "project_id", unique=True),
        CheckConstraint(
            "warning_ratio > 0 AND warning_ratio <= 1",
            name="ck_project_token_budgets_warning_ratio",
        ),
        CheckConstraint(
            "daily_tokens IS NULL OR daily_tokens > 0",
            name="ck_project_token_budgets_daily_positive",
        ),
        CheckConstraint(
            "monthly_tokens IS NULL OR monthly_tokens > 0",
            name="ck_project_token_budgets_monthly_positive",
        ),
        CheckConstraint(
            "total_tokens IS NULL OR total_tokens > 0",
            name="ck_project_token_budgets_total_positive",
        ),
        CheckConstraint(
            "version >= 1",
            name="ck_project_token_budgets_version_positive",
        ),
    )


__all__ = ["ProjectTokenBudget"]
