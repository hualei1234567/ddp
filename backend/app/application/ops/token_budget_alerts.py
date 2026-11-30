"""Token 预算告警投递（V61-019）。

## 缺口

预算判定（``domain/annotation/token_budget``）与只读端点早已就绪，但预算
只能每次查询时现传——**没有持久化配置就没有主动告警的触发点**：没人查询
就永远发现不了超限。本模块把"周期性评估 + 投递"接上。

## 为什么是留痕类而不是投递类

与 ``annotation/overdue_alerts`` 同一判断：仓库当前没有任何站内信/邮件/IM
消费者。把事件标成投递类（``dispatch=True``）只会得到一条永不消费的
``PENDING`` 消息，正是 R-13 要消灭的形态。因此按留痕类写入（``RECORDED``），
供审计查询与后续消费者使用；接入真实通知时再改登记为投递类。

## 去重

同一「项目 + 月份窗口」只投递一次（``last_alerted_window``）。否则每轮巡检
都会为同一个超限再发一条，把告警通道刷成噪声——噪声里的真告警等于没有告警。

## 失败隔离

单个项目失败只回滚该项目并继续；下一轮重试。一个项目的坏数据不能阻断
其它项目的告警。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid5

from sqlalchemy.exc import SQLAlchemyError

from app.application.annotation.audit import record_change
from app.application.annotation.ports import AuditRepository, OutboxRepository
from app.application.ops.token_ledger import (
    evaluate_project_token_budget,
    read_cost_ledger,
    usage_from_snapshot,
)
from app.domain.annotation.token_budget import (
    BudgetUsage,
    TokenBudgetEvaluation,
    TokenBudgetPolicy,
    TokenBudgetStatus,
)
from app.domain.annotation.token_usage import COST_QUANTUM
from app.domain.identity.models import ProjectScope

logger = logging.getLogger("ddp.application.ops.token_budget_alerts")

#: 预算告警事件类型（留痕类）。消费计划见模块文档。
TOKEN_BUDGET_ALERT_EVENT = "ops.token_budget.exceeded"  # noqa: S105 - 事件类型名，不是凭据
_RESOURCE_TYPE = "PROJECT_TOKEN_BUDGET"
#: 事件 id 的确定性命名空间：同一「项目 + 窗口」永远得到同一个 id。
_ALERT_NAMESPACE = UUID("7c1e4b2a-9d3f-4e58-b6a7-1f0c2d3e4a5b")


class BudgetAlertOutcome(StrEnum):
    EMITTED = "EMITTED"
    ALREADY_ALERTED = "ALREADY_ALERTED"
    NOT_BREACHED = "NOT_BREACHED"
    DISABLED = "DISABLED"


@dataclass(frozen=True, slots=True)
class TokenBudgetAlertResult:
    scanned: int
    emitted: int
    already_alerted: int
    not_breached: int


def budget_alert_window(now: datetime) -> str:
    """去重窗口：按 UTC 月份（``YYYY-MM``）。

    为什么按月而不是按天：预算是月度/总量口径，按天去重会让同一次超限在
    一个月内反复告警；按项目整体去重又会让"上个月已告警"掩盖"这个月又超了"。
    """
    return now.astimezone(UTC).strftime("%Y-%m")


def budget_alert_event_id(project_id: UUID, window: str) -> UUID:
    """由「项目 + 窗口」确定性派生事件 id；并发重复写入会撞主键。"""
    return uuid5(_ALERT_NAMESPACE, f"{TOKEN_BUDGET_ALERT_EVENT}:{project_id}:{window}")


class TokenBudgetAlertSweep:
    """巡检用例：对开启告警的项目评估预算，超限时投递一次留痕。"""

    def __init__(
        self,
        *,
        budgets: object,
        audit: AuditRepository,
        outbox: OutboxRepository,
        uow: object,
        session: object,
    ) -> None:
        self._budgets = budgets
        self._audit = audit
        self._outbox = outbox
        self._uow = uow
        self._session = session

    def run_once(self, *, limit: int = 100, now: datetime | None = None) -> TokenBudgetAlertResult:
        moment = now or datetime.now(UTC)
        window = budget_alert_window(moment)
        project_ids = self._budgets.list_alerting_projects(limit=limit)  # type: ignore[attr-defined]
        emitted = already = not_breached = 0
        for project_id in project_ids:
            try:
                outcome = self._evaluate_one(project_id, window=window, now=moment)
            except SQLAlchemyError:
                self._uow.rollback()  # type: ignore[attr-defined]
                logger.exception(
                    "Token 预算告警失败，下一轮重试", extra={"project_id": str(project_id)}
                )
                continue
            if outcome is BudgetAlertOutcome.EMITTED:
                emitted += 1
            elif outcome is BudgetAlertOutcome.ALREADY_ALERTED:
                already += 1
            else:
                not_breached += 1
        result = TokenBudgetAlertResult(
            scanned=len(project_ids),
            emitted=emitted,
            already_alerted=already,
            not_breached=not_breached,
        )
        logger.info(
            "Token 预算巡检完成",
            extra={
                "scanned": result.scanned,
                "emitted": result.emitted,
                "already_alerted": result.already_alerted,
            },
        )
        return result

    def _evaluate_one(self, project_id: UUID, *, window: str, now: datetime) -> BudgetAlertOutcome:
        row = self._budgets.get_row(project_id)  # type: ignore[attr-defined]
        if row is None or not row.alert_enabled:
            return BudgetAlertOutcome.DISABLED
        policy = self._budgets.get(project_id)  # type: ignore[attr-defined]
        if policy is None or not policy.is_configured:
            return BudgetAlertOutcome.NOT_BREACHED

        # 台账快照本身不带时间切片（``usage_from_snapshot`` 的 monthly_tokens
        # 恒为 None）。巡检必须**自己**按月份窗口聚合，否则月度预算永远
        # 判为 UNKNOWN、告警永不触发。
        usage = _monthly_usage(self._session, project_id, policy, now=now)  # type: ignore[arg-type]
        _, evaluation = evaluate_project_token_budget(
            self._session,  # type: ignore[arg-type]
            policy=policy,
            project_id=project_id,
            now=now,
            usage=usage,
        )
        if not _should_alert(evaluation):
            return BudgetAlertOutcome.NOT_BREACHED
        if row.last_alerted_window == window:
            return BudgetAlertOutcome.ALREADY_ALERTED

        payload = _alert_payload(project_id, window, evaluation, now)
        record_change(
            self._audit,
            self._outbox,
            ProjectScope(project_id, actor_id=row.updated_by or row.created_by or project_id),
            resource_type=_RESOURCE_TYPE,
            resource_id=project_id,
            action="alert",
            from_status=None,
            to_status=evaluation.status.value,
            reason=None,
            request_id=None,
            details=dict(payload),
            event_type=TOKEN_BUDGET_ALERT_EVENT,
            event_payload=payload,
            occurred_at=now,
            event_id=budget_alert_event_id(project_id, window),
        )
        self._budgets.mark_alerted(project_id, window, now=now)  # type: ignore[attr-defined]
        self._uow.commit()  # type: ignore[attr-defined]
        return BudgetAlertOutcome.EMITTED


def _monthly_usage(
    session: object,
    project_id: UUID,
    policy: TokenBudgetPolicy,
    *,
    now: datetime,
) -> BudgetUsage:
    """按 UTC 月份窗口聚合 tokens 与成本，并保留全量口径。

    为什么在巡检里做而不在 ``usage_from_snapshot`` 里：那个函数是**纯函数**，
    不查库；时间窗聚合需要 SQL。放在这里可以让"窗口怎么算"只有一处实现。
    """
    from sqlalchemy import func, select

    from app.infrastructure.db.models.annotation_ai_token_usage import AiTokenUsage

    # 数据库列是 ``timestamptz``（PostgreSQL）或 ISO 文本（SQLite）。两种方言
    # 都按 UTC 存储，因此窗口边界必须用**带 UTC 时区**的 datetime 比较；
    # 用 naive 值会让 SQLite 的字符串比较退化成"永远不命中"。
    start = now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = now.astimezone(UTC)
    monthly_row = session.execute(  # type: ignore[attr-defined]
        select(
            func.coalesce(func.sum(AiTokenUsage.input_tokens + AiTokenUsage.output_tokens), 0),
            func.sum(AiTokenUsage.cost_estimate),
        ).where(
            AiTokenUsage.project_id == project_id,
            AiTokenUsage.occurred_at >= start,
            AiTokenUsage.occurred_at <= end,
        )
    ).one()
    monthly_tokens = int(monthly_row[0] or 0)
    monthly_cost = (
        None if monthly_row[1] is None else Decimal(str(monthly_row[1])).quantize(COST_QUANTUM)
    )

    snapshot = read_cost_ledger(session, project_id=project_id, now=now)  # type: ignore[arg-type]
    total_usage = usage_from_snapshot(snapshot)
    return BudgetUsage(
        daily_tokens=None,
        monthly_tokens=monthly_tokens,
        total_tokens=total_usage.total_tokens,
        monthly_cost_usd=monthly_cost,
        total_cost_usd=total_usage.total_cost_usd,
    )


def _should_alert(evaluation: TokenBudgetEvaluation) -> bool:
    """只有 ``EXCEEDED`` 才告警；``WARNING`` 留给报表，避免告警疲劳。"""
    return evaluation.status is TokenBudgetStatus.EXCEEDED


def _alert_payload(
    project_id: UUID,
    window: str,
    evaluation: TokenBudgetEvaluation,
    now: datetime,
) -> dict[str, object]:
    return {
        "project_id": str(project_id),
        "window": window,
        "status": evaluation.status.value,
        "breached_dimensions": [item.value for item in evaluation.breached_dimensions],
        "warning_dimensions": [item.value for item in evaluation.warning_dimensions],
        "policy": evaluation.policy.to_payload(),
        "dimensions": [item.to_payload() for item in evaluation.dimensions],
        "occurred_at": now.isoformat(),
    }


__all__ = [
    "BudgetAlertOutcome",
    "TOKEN_BUDGET_ALERT_EVENT",
    "TokenBudgetAlertResult",
    "TokenBudgetAlertSweep",
    "budget_alert_event_id",
    "budget_alert_window",
]
