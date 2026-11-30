"""标注运营快照 HTTP 路由（V61-018，蓝图 N6）。

## 为什么需要这一层

标注运营的 SLO 事实此前**只存在于 Prometheus 指标里**
（``ddp_annotation_records_approved_1h`` / ``ddp_annotation_honeypot_paused``
/ ``ddp_annotation_backflow_received_cases``），业务人员与项目经理看不到
——他们不会去查 ``/metrics``，也不该被要求会写 PromQL。

本端点把这些指标以**项目级 JSON 快照**的形式暴露出来。

## 与 ``/metrics`` 的口径差异

``/metrics`` 是全局运维视角（不带项目过滤，标签只有 ``status``）；本端点是
项目视角（强制 ``project_id`` 隔离）。两者口径不同、权限不同，不能互相替代。

## 权限

读权限（项目成员）。运营快照只含聚合计数，不含任何标注内容本身。
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import DbSession
from app.api.v1.annotation_common import ReadScope
from app.application.annotation.operations import APPROVAL_WINDOW, collect_annotation_operations

router = APIRouter(prefix="/projects/{project_id}", tags=["annotation-quality"])


class AnnotationOperationsSnapshotOut(BaseModel):
    """项目级标注运营快照。

    所有计数都是非负整数；``window_start`` / ``generated_at`` 是 UTC aware
    时间。``approved_last_hour`` 的窗口是口径的一部分，随响应返回——
    调用方不需要猜「近 1 小时」从哪一刻算起。
    """

    project_id: UUID = Field(description="项目 ID")
    approved_last_hour: int = Field(
        ge=0,
        description=(
            "近 1 小时内审核通过的标注记录数。"
            "取 ``annotation_records``（审核通过后记录状态的权威表），"
            "不是提交次数——一次提交可含多条记录"
        ),
    )
    backflow_pending: int = Field(
        ge=0,
        description="待转换的回流案例数（``status=RECEIVED`` 的受理态）",
    )
    honeypot_paused: int = Field(
        ge=0,
        description=("被黄金题熔断暂停的标注员数。越高说明标注质量或题目难度越异常"),
    )
    overdue_tasks: int = Field(
        ge=0,
        description="已过 ``due_at`` 且未进入终态（COMPLETED/CANCELLED/ARCHIVED）的标注任务数",
    )
    window_start: datetime = Field(description="通过量滑动窗口起点（UTC）")
    generated_at: datetime = Field(description="快照生成时间（UTC）")


@router.get(
    "/annotation-operations",
    response_model=AnnotationOperationsSnapshotOut,
    summary="标注运营快照（通过量 / 积压 / 熔断 / 逾期）",
)
def get_annotation_operations(
    scope: ReadScope,
    session: DbSession,
) -> AnnotationOperationsSnapshotOut:
    """读取当前项目的标注运营快照。

    只读聚合查询：不写库、不改动任何业务行。项目隔离由 ``scope`` 强制，
    跨项目的计数不会出现在本响应里。

    四个计数各自独立，任一为 0 都是**真实的 0**（不是「无数据」）——
    与 Token 预算的 ``UNKNOWN`` 语义不同：这里没有「未配置」的概念。
    """
    snapshot = collect_annotation_operations(session, project_id=scope.project_id)
    return AnnotationOperationsSnapshotOut(
        project_id=snapshot.project_id,
        approved_last_hour=snapshot.approved_last_hour,
        backflow_pending=snapshot.backflow_pending,
        honeypot_paused=snapshot.honeypot_paused,
        overdue_tasks=snapshot.overdue_tasks,
        window_start=snapshot.window_start,
        generated_at=snapshot.generated_at,
    )


__all__ = [
    "APPROVAL_WINDOW",
    "AnnotationOperationsSnapshotOut",
    "router",
]
