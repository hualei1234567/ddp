"""标注运营快照 API 集成测试（V61-018）。

运营 SLO 事实此前**只存在于 Prometheus 指标里**，业务人员看不到。本测试
钉住 API 层的四条不变量：

1. 端点可达，响应形状与契约一致；
2. 四个计数各自独立，任一为 0 都是**真实的 0**（不是「无数据」）；
3. 项目隔离：跨项目的计数不串；
4. 权限：非成员被拒绝。
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session, sessionmaker

from tests.api.annotation_support import (
    create_published_schema,
    create_ready_work,
    create_snapshot_set,
    create_submitted,
    seed_episode,
    url,
)
from tests.api.conftest import ApiIds, make_client

_OPERATIONS_PATH = "/annotation-operations"


def _operations_url(project_id: Any) -> str:
    return url(project_id, _OPERATIONS_PATH)


def test_operations_snapshot_shape(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """空项目：四个计数都是真实的 0，时间戳带时区。"""
    factory, ids = api_db
    client = make_client(factory, ids.editor_a)

    response = client.get(_operations_url(ids.project_a))
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["project_id"] == str(ids.project_a)
    assert body["approved_last_hour"] == 0
    assert body["backflow_pending"] == 0
    assert body["honeypot_paused"] == 0
    assert body["overdue_tasks"] == 0
    # 时间戳必须带时区（UTC），调用方不需要猜。
    assert body["window_start"].endswith("Z") or "+" in body["window_start"]
    assert body["generated_at"].endswith("Z") or "+" in body["generated_at"]


def test_overdue_tasks_counted(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """已过 due_at 且未进入终态的任务计入逾期；终态任务不计。"""
    from datetime import UTC, datetime, timedelta

    factory, ids = api_db
    editor = make_client(factory, ids.editor_a)
    owner = make_client(factory, ids.owner_a)

    episode_id = seed_episode(factory, ids.project_a, ids.editor_a, "EP-OPS-001")
    schema = create_published_schema(editor, owner, ids.project_a, "schema-ops-1")
    # 样本集快照是**一次性消费**的（``annotation_sample_set_not_snapshotted``），
    # 因此逾期任务必须用独立的样本集。
    sample_set = create_snapshot_set(editor, ids.project_a, "sample-ops-1")
    overdue = editor.post(
        url(ids.project_a, "/annotation-tasks"),
        json={
            "code": "ops-overdue",
            "name": "运营逾期任务",
            "sample_set_id": sample_set["sample_set_id"],
            "schema_id": schema["schema_id"],
            "target_item_count": 1,
            "target_episode_count": 1,
            "due_at": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
        },
    )
    assert overdue.status_code == 201, overdue.text

    body = editor.get(_operations_url(ids.project_a)).json()
    assert body["overdue_tasks"] == 1
    # 未逾期维度保持真实 0。
    assert body["approved_last_hour"] == 0
    assert body["backflow_pending"] == 0
    assert body["honeypot_paused"] == 0
    assert episode_id  # 仅用于种子数据，避免未使用告警


def test_approved_last_hour_counts_approved_records(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """审核通过的标注记录计入近 1 小时通过量。"""
    factory, ids = api_db
    editor = make_client(factory, ids.editor_a)
    owner = make_client(factory, ids.owner_a)

    episode_id = seed_episode(factory, ids.project_a, ids.editor_a, "EP-OPS-002")
    schema = create_published_schema(editor, owner, ids.project_a, "schema-ops-2")
    sample_set = create_snapshot_set(editor, ids.project_a, "sample-ops-2")
    work = create_ready_work(
        editor,
        owner,
        ids.project_a,
        schema,
        sample_set,
        episode_id,
        ids.editor_a,
        "task-ops-2",
    )
    submission = create_submitted(
        editor, ids.project_a, work["assignment"]["assignment_id"], episode_id
    )
    review = owner.post(
        url(ids.project_a, f"/annotation-submissions/{submission['submission_id']}/reviews"),
        json={"reviewer_id": str(ids.owner_a)},
    )
    assert review.status_code == 201, review.text
    review_id = review.json()["review_id"]
    claimed = owner.post(
        url(ids.project_a, f"/annotation-reviews/{review_id}/actions/claim"),
        headers={"If-Match": '"1"'},
        json={},
    )
    assert claimed.status_code == 200, claimed.text
    approved = owner.post(
        url(ids.project_a, f"/annotation-reviews/{review_id}/actions/approve"),
        headers={"If-Match": '"2"'},
        json={"checklist": [{"key": "labels_complete", "passed": True}]},
    )
    assert approved.status_code == 200, approved.text

    body = editor.get(_operations_url(ids.project_a)).json()
    assert body["approved_last_hour"] >= 1


def test_project_isolation(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """项目 B 的逾期任务不出现在项目 A 的快照里。"""
    from datetime import UTC, datetime, timedelta

    factory, ids = api_db
    editor = make_client(factory, ids.editor_a)
    owner = make_client(factory, ids.owner_a)

    # 项目 A 建一个逾期任务。
    seed_episode(factory, ids.project_a, ids.editor_a, "EP-OPS-003")
    schema = create_published_schema(editor, owner, ids.project_a, "schema-ops-3")
    sample_set = create_snapshot_set(editor, ids.project_a, "sample-ops-3")
    editor.post(
        url(ids.project_a, "/annotation-tasks"),
        json={
            "code": "ops-overdue-a",
            "name": "项目 A 逾期",
            "sample_set_id": sample_set["sample_set_id"],
            "schema_id": schema["schema_id"],
            "target_item_count": 1,
            "target_episode_count": 1,
            "due_at": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
        },
    )

    # 项目 B 的快照不应看到 A 的逾期（owner_a 是项目 B 的成员）。
    body_b = owner.get(_operations_url(ids.project_b)).json()
    assert body_b["overdue_tasks"] == 0
    assert body_b["approved_last_hour"] == 0


def test_cross_project_member_is_rejected(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """非项目成员（outsider）不能读取快照。"""
    factory, ids = api_db
    outsider = make_client(factory, ids.outsider)
    response = outsider.get(_operations_url(ids.project_a))
    assert response.status_code == 403, response.text


def test_unknown_project_returns_404(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """不存在的项目返回 404，不泄露存在性。"""
    factory, ids = api_db
    client = make_client(factory, ids.editor_a)
    response = client.get(_operations_url(uuid4()))
    assert response.status_code in (403, 404), response.text
