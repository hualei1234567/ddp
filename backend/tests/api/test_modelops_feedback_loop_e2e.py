"""Badcase→DataRequest 闭环真实数据 E2E（V61-013/014 收口）。

一条测试函数走完整闭环：失败评测 → Badcase 反馈 → 数据需求（自动归因）
→ 状态机推进（submit/approve/plan/start）→ 补测评测 + link-retest
→ satisfy → close 门禁（未 link-retest 拒绝、link 后放行）。

全程使用真实 API（TestClient.post/get）+ 真实 SQLite + 真实身份仓储，
不直调仓储层；不触碰任何业务代码。
"""

from __future__ import annotations

from uuid import uuid4

from tests.api.dataset_support import url
from tests.api.export_support import build_frozen_version
from tests.api.modelops_support import FakeInspector
from tests.api.modelops_support import callback as _callback
from tests.api.modelops_support import client as _client
from tests.api.modelops_support import model_payload as _model_payload
from tests.api.modelops_support import ready_version as _ready_version


def _action(client, project_id, requirement_id: str, action: str, version: int, **payload) -> dict:
    """对需求执行一次状态机动作，返回响应 JSON（调用方自行断言码）。"""
    resp = client.post(
        url(project_id, f"/data-requirements/{requirement_id}/actions/{action}"),
        headers={"If-Match": f'"{version}"'},
        json=payload or {},
    )
    return {"status_code": resp.status_code, "body": resp.json(), "text": resp.text}


def test_badcase_to_requirement_full_loop_e2e(api_db) -> None:
    """评测失败 → 反馈归因 → 需求状态机 → 补测关联 → 带门禁关闭。"""
    factory, ids = api_db
    inspector = FakeInspector(128)
    editor = _client(factory, ids.editor_a, inspector)
    owner = _client(factory, ids.owner_a, inspector)

    # ── 段 1：失败评测（真实冻结数据集版本） ────────────────────────
    context = build_frozen_version(factory, ids)
    version_id = context["version_id"]

    model = editor.post(url(ids.project_a, "/models"), json=_model_payload(ids.owner_a))
    assert model.status_code == 201, model.text
    model_id = model.json()["model_id"]

    # 复用现有测试基线：走 ready 版本（含产物校验通过）以便评测可用。
    ready = _ready_version(editor, ids.project_a, model_id)
    mv_id = ready["model_version_id"]

    evaluation = editor.post(
        url(ids.project_a, "/evaluations"),
        json={
            "model_version_id": mv_id,
            "dataset_version_id": str(version_id),
            "metrics": {},
            "thresholds": {"success_rate": {"min": 0.9}},
        },
    )
    assert evaluation.status_code == 202, evaluation.text
    eval_body = evaluation.json()
    assert eval_body["status"] == "QUEUED"

    callback = _callback(
        editor,
        {
            "event_id": f"evt-{uuid4().hex[:8]}",
            "adapter_version": "1.0.0",
            "event_type": "evaluation.completed",
            "project_id": str(ids.project_a),
            "evaluation_id": eval_body["evaluation_id"],
            "metrics": {"success_rate": 0.42},
        },
    )
    assert callback.status_code == 204, callback.text
    done = editor.get(url(ids.project_a, f"/evaluations/{eval_body['evaluation_id']}")).json()
    assert done["status"] == "SUCCEEDED"
    assert done["verdict"] == "FAIL"

    # ── 段 2：Badcase 反馈 → 需求（验证自动归因） ─────────────────
    feedback = editor.post(
        url(ids.project_a, "/model-feedback"),
        json={
            "model_version_id": mv_id,
            "evaluation_id": eval_body["evaluation_id"],
            "issue_type": "SCENE_COVERAGE",
            "severity": "MAJOR",
            "description": "厨房场景抓取成功率仅 0.42",
            "dimensions": [
                {
                    "dimension_type": "SCENE",
                    "dimension_value": "kitchen",
                    "current_count": 2,
                    "target_count": 10,
                }
            ],
            "evidence_refs": ["evaluations/report.json"],
        },
    )
    assert feedback.status_code == 201, feedback.text
    fb = feedback.json()

    converted = editor.post(
        url(ids.project_a, f"/model-feedback/{fb['feedback_id']}/actions/create-requirement"),
        headers={"If-Match": f'"{fb["version"]}"'},
        json={"requirement_code": f"DR-{uuid4().hex[:6]}", "target_episode_count": 8},
    )
    assert converted.status_code == 200, converted.text
    assert converted.json()["status"] == "REQUIREMENT_CREATED"
    req_id = converted.json()["converted_requirement_id"]

    requirement = editor.get(url(ids.project_a, f"/data-requirements/{req_id}")).json()
    # 归因链：source_feedback_ids / source_evaluation_ids 自动填充。
    assert requirement["source_feedback_ids"] == [fb["feedback_id"]]
    assert requirement["source_evaluation_ids"] == [eval_body["evaluation_id"]]

    # ── 段 3：状态机 submit → approve → plan → start ──────────────
    r = _action(editor, ids.project_a, req_id, "submit", requirement["version"])
    assert r["status_code"] == 200, r["text"]
    assert r["body"]["status"] == "SUBMITTED"

    # 提交人不得自批。
    self_approve = _action(editor, ids.project_a, req_id, "approve", r["body"]["version"])
    assert self_approve["status_code"] == 403

    r = _action(owner, ids.project_a, req_id, "approve", r["body"]["version"])
    assert r["status_code"] == 200, r["text"]
    assert r["body"]["status"] == "APPROVED"

    r = _action(editor, ids.project_a, req_id, "plan", r["body"]["version"])
    assert r["status_code"] == 200, r["text"]
    assert r["body"]["status"] == "PLANNED"

    r = _action(editor, ids.project_a, req_id, "start", r["body"]["version"])
    assert r["status_code"] == 200, r["text"]
    assert r["body"]["status"] == "IN_PROGRESS"

    # ── 段 4：补测评测 + satisfy + close 门禁 ─────────────────────
    retest = editor.post(
        url(ids.project_a, "/evaluations"),
        json={
            "model_version_id": mv_id,
            "dataset_version_id": str(version_id),
            "metrics": {},
            "thresholds": {"success_rate": {"min": 0.9}},
        },
    )
    assert retest.status_code == 202, retest.text
    retest_id = retest.json()["evaluation_id"]
    passed = _callback(
        editor,
        {
            "event_id": f"evt-{uuid4().hex[:8]}",
            "adapter_version": "1.0.0",
            "event_type": "evaluation.completed",
            "project_id": str(ids.project_a),
            "evaluation_id": retest_id,
            "metrics": {"success_rate": 0.95},
        },
    )
    assert passed.status_code == 204, passed.text

    satisfied = _action(
        owner,
        ids.project_a,
        req_id,
        "satisfy",
        r["body"]["version"],
        dataset_version_ids=[str(version_id)],
        satisfaction_evidence_ref="datasets/frozen/report.json",
    )
    assert satisfied["status_code"] == 200, satisfied["text"]
    assert satisfied["body"]["status"] == "SATISFIED"
    assert satisfied["body"]["linked_dataset_version_ids"] == [str(version_id)]

    # close 门禁：SATISFIED 但未 link-retest → 拒绝。
    close_early = _action(owner, ids.project_a, req_id, "close", satisfied["body"]["version"])
    assert close_early["status_code"] == 409, close_early["text"]

    linked = _action(
        owner,
        ids.project_a,
        req_id,
        "link-retest",
        satisfied["body"]["version"],
        evaluation_id=retest_id,
    )
    assert linked["status_code"] == 200, linked["text"]
    assert linked["body"]["retest_evaluation_ids"] == [retest_id]

    closed = _action(owner, ids.project_a, req_id, "close", linked["body"]["version"])
    assert closed["status_code"] == 200, closed["text"]
    assert closed["body"]["status"] == "CLOSED"

    final = editor.get(url(ids.project_a, f"/data-requirements/{req_id}")).json()
    assert final["status"] == "CLOSED"
    assert final["retest_evaluation_ids"] == [retest_id]
    assert final["source_feedback_ids"] == [fb["feedback_id"]]
