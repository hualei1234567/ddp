"""标注运营快照（V61-018，蓝图 N6）。

## 缺口

标注运营的 SLO 事实**只存在于 Prometheus 指标里**（``ddp_annotation_records_approved_1h``
/ ``ddp_annotation_honeypot_paused`` / ``ddp_annotation_backflow_received_cases``），
业务人员与项目经理看不到——他们不会去查 ``/metrics``，也不该被要求会写 PromQL。

本模块把这些指标以**项目级 JSON 快照**的形式暴露出来。

## 为什么单独一个用例，而不是复用 ``collect_business_snapshot``

后者是**全局运维视角**（不带项目过滤，标签只有 ``status``），它的调用方是
``/metrics`` 采集器。运营快照是**项目视角**（强制 ``project_id`` 隔离），
两者口径不同、权限不同、失败隔离要求不同。硬塞进一个函数会让"给谁看"
变得含糊——这正是本项目反复批评的"万能 service"。

## 口径

- **通过量**：``annotation_records`` 中 ``status=APPROVED`` 且 ``approved_at``
  落在滑动窗口内的行数。窗口是口径的一部分，随响应返回。
- **积压**：``annotation_backflow_cases`` 中 ``status=RECEIVED``（受理态、
  待转换）的行数。
- **熔断**：``annotation_honeypot_state`` 中 ``state=PAUSED`` 的行数
  ——被黄金题熔断暂停的标注员数，越高说明质量或题目难度越异常。
- **逾期**：``annotation_tasks`` 中已过 ``due_at`` 且未进入终态的任务数。

所有计数都用**同一份领域枚举**取值，不在本模块另造字符串。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.annotation.backflow import BackflowStatus
from app.domain.annotation.enums import AnnotationRecordStatus, AnnotationTaskStatus
from app.domain.annotation.honeypot_breaker import BreakerState
from app.infrastructure.db.models.annotation_backflow_case import AnnotationBackflowCase
from app.infrastructure.db.models.annotation_honeypot_state import AnnotationHoneypotState
from app.infrastructure.db.models.annotation_results import AnnotationRecord
from app.infrastructure.db.models.annotation_work import AnnotationTask

#: 通过量的滑动窗口。与 ``repositories/observability.ANNOTATION_APPROVAL_WINDOW``
#: 同口径——两处都是「近 1 小时通过量」，改一处必须改另一处（有测试钉住）。
APPROVAL_WINDOW = timedelta(hours=1)

#: 已进入终态、不再算逾期的任务状态。与 ``annotation_tasks`` 状态机一致。
_TERMINAL_TASK_STATUSES = frozenset(
    {
        AnnotationTaskStatus.COMPLETED.value,
        AnnotationTaskStatus.CANCELLED.value,
        AnnotationTaskStatus.ARCHIVED.value,
    }
)


@dataclass(frozen=True, slots=True)
class AnnotationOperationsSnapshot:
    """项目级标注运营快照。

    所有计数字段都是**非负整数**；``window_start`` / ``generated_at`` 是
    UTC aware 时间，调用方不需要再做时区推断。
    """

    project_id: UUID
    approved_last_hour: int
    backflow_pending: int
    honeypot_paused: int
    overdue_tasks: int
    window_start: datetime
    generated_at: datetime

    def to_payload(self) -> dict[str, object]:
        return {
            "project_id": str(self.project_id),
            "approved_last_hour": self.approved_last_hour,
            "backflow_pending": self.backflow_pending,
            "honeypot_paused": self.honeypot_paused,
            "overdue_tasks": self.overdue_tasks,
            "window_start": self.window_start.isoformat(),
            "generated_at": self.generated_at.isoformat(),
        }


def _count_approved_recent(session: Session, project_id: UUID, *, window_start: datetime) -> int:
    """近窗口内审核通过的标注记录数（项目隔离）。"""
    return int(
        session.execute(
            select(func.count())
            .select_from(AnnotationRecord)
            .where(
                AnnotationRecord.project_id == project_id,
                AnnotationRecord.status == AnnotationRecordStatus.APPROVED.value,
                AnnotationRecord.approved_at >= window_start,
            )
        ).scalar_one()
    )


def _count_backflow_pending(session: Session, project_id: UUID) -> int:
    """待转换的回流案例数（受理态）。"""
    return int(
        session.execute(
            select(func.count())
            .select_from(AnnotationBackflowCase)
            .where(
                AnnotationBackflowCase.project_id == project_id,
                AnnotationBackflowCase.status == BackflowStatus.RECEIVED.value,
            )
        ).scalar_one()
    )


def _count_honeypot_paused(session: Session, project_id: UUID) -> int:
    """被黄金题熔断暂停的标注员数（项目隔离）。

    ``annotation_honeypot_state`` 没有 ``project_id`` 列——它的隔离键是
    ``(annotator_id, project_id)`` 的复合唯一约束。这里通过 ``project_id``
    过滤，与 ``repositories/observability`` 的全局计数口径不同（那是运维视角）。
    """
    return int(
        session.execute(
            select(func.count())
            .select_from(AnnotationHoneypotState)
            .where(
                AnnotationHoneypotState.project_id == project_id,
                AnnotationHoneypotState.state == BreakerState.PAUSED.value,
            )
        ).scalar_one()
    )


def _count_overdue_tasks(session: Session, project_id: UUID, *, now: datetime) -> int:
    """已过截止时间且未进入终态的任务数。"""
    return int(
        session.execute(
            select(func.count())
            .select_from(AnnotationTask)
            .where(
                AnnotationTask.project_id == project_id,
                AnnotationTask.due_at.is_not(None),
                AnnotationTask.due_at < now,
                AnnotationTask.status.not_in(_TERMINAL_TASK_STATUSES),
            )
        ).scalar_one()
    )


def collect_annotation_operations(
    session: Session,
    *,
    project_id: UUID,
    now: datetime | None = None,
) -> AnnotationOperationsSnapshot:
    """采集一次项目级标注运营快照。

     should be called inside a read-only transaction by the caller; this
    function does not commit or roll back.
    """
    moment = now or datetime.now(UTC)
    window_start = moment - APPROVAL_WINDOW
    return AnnotationOperationsSnapshot(
        project_id=project_id,
        approved_last_hour=_count_approved_recent(session, project_id, window_start=window_start),
        backflow_pending=_count_backflow_pending(session, project_id),
        honeypot_paused=_count_honeypot_paused(session, project_id),
        overdue_tasks=_count_overdue_tasks(session, project_id, now=moment),
        window_start=window_start,
        generated_at=moment,
    )


__all__ = [
    "APPROVAL_WINDOW",
    "AnnotationOperationsSnapshot",
    "collect_annotation_operations",
]
