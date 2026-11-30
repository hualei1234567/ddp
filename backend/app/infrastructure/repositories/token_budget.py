"""项目 Token 预算配置仓储（V61-019）。

约定与其它仓储一致：只 ``flush``，事务提交由应用用例显式 ``commit``；
返回不可变领域对象，不把 ORM 实体泄给上层。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.domain.annotation.token_budget import TokenBudgetPolicy
from app.infrastructure.db.models.token_budget import ProjectTokenBudget


class SqlProjectTokenBudgetRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, project_id: UUID) -> TokenBudgetPolicy | None:
        """读取项目预算；未配置返回 ``None``（不是"全不限"的空策略）。"""
        row = self._session.scalar(
            select(ProjectTokenBudget).where(ProjectTokenBudget.project_id == project_id)
        )
        return _to_policy(row) if row is not None else None

    def get_row(self, project_id: UUID) -> ProjectTokenBudget | None:
        return self._session.scalar(
            select(ProjectTokenBudget).where(ProjectTokenBudget.project_id == project_id)
        )

    def upsert(
        self,
        project_id: UUID,
        policy: TokenBudgetPolicy,
        *,
        alert_enabled: bool,
        expected_version: int | None,
        actor_id: UUID,
        now: datetime | None = None,
    ) -> TokenBudgetPolicy:
        """创建或整体替换预算配置。

        ``expected_version`` 为 ``None`` 表示"创建"：已存在时返回 409，
        避免并发创建出两套预算（唯一索引是最后一道闸）。
        """
        moment = now or datetime.now(UTC)
        row = self.get_row(project_id)
        if row is None:
            if expected_version is not None:
                raise ConflictError("项目尚未配置预算，无法按版本更新")
            row = ProjectTokenBudget(
                id=uuid4(),
                project_id=project_id,
                version=1,
                created_by=actor_id,
                updated_by=actor_id,
                created_at=moment,
                updated_at=moment,
            )
            self._session.add(row)
        else:
            if expected_version is None:
                raise ConflictError("项目已存在预算配置，请携带 If-Match 版本号")
            if row.version != expected_version:
                raise ConflictError("预算配置已被其他人修改，请刷新后重试")
            row.version = expected_version + 1
            row.updated_by = actor_id
            row.updated_at = moment

        row.daily_tokens = policy.daily_tokens
        row.monthly_tokens = policy.monthly_tokens
        row.total_tokens = policy.total_tokens
        row.monthly_cost_usd = policy.monthly_cost_usd
        row.total_cost_usd = policy.total_cost_usd
        row.warning_ratio = Decimal(str(policy.warning_ratio))
        row.alert_enabled = alert_enabled
        self._session.flush()
        return _to_policy(row)

    def mark_alerted(self, project_id: UUID, window: str, *, now: datetime) -> None:
        """记录"该窗口已投递过告警"，用于跨轮次去重。"""
        row = self.get_row(project_id)
        if row is None:
            return
        row.last_alerted_window = window
        row.updated_at = now
        self._session.flush()

    def list_alerting_projects(self, *, limit: int) -> list[UUID]:
        """列出开启了告警的项目；巡检按此顺序评估，避免全表扫描。"""
        return list(
            self._session.scalars(
                select(ProjectTokenBudget.project_id)
                .where(ProjectTokenBudget.alert_enabled.is_(True))
                .order_by(ProjectTokenBudget.project_id)
                .limit(limit)
            ).all()
        )


def _to_policy(row: ProjectTokenBudget) -> TokenBudgetPolicy:
    return TokenBudgetPolicy(
        daily_tokens=row.daily_tokens,
        monthly_tokens=row.monthly_tokens,
        total_tokens=row.total_tokens,
        monthly_cost_usd=row.monthly_cost_usd,
        total_cost_usd=row.total_cost_usd,
        warning_ratio=float(row.warning_ratio),
    )


__all__ = ["SqlProjectTokenBudgetRepository"]
