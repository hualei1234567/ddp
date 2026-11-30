"""V61-016：Episode 隔离恢复流程（``INVALIDATED → PENDING``）。

三条不变量：
1. 恢复必须带原因（无原因 422）——恢复意味着"确认问题已处理"；
2. 恢复后清空 ``failure_reason`` 与质检结论（重新走流水线，不继承旧失败）；
3. 只有 ``INVALIDATED`` 可恢复；``PENDING`` 等未失效状态不可
   （``REJECTED`` 是质检结论、``ARCHIVED`` 是主动归档，都不应恢复）。
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, make_client
from tests.api.ddp310_support import (
    episode_payload,
    project_url,
    seed_valid_asset,
)
from tests.fakes_s3 import FakeMultipartStorage


@pytest.fixture()
def episode_api(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> tuple[Any, ApiIds, UUID]:
    factory, ids = api_db
    client = make_client(factory, ids.editor_a, object_storage=FakeMultipartStorage())
    asset_id = seed_valid_asset(
        factory, ids.project_a, ids.editor_a, label="a", metadata={"source_fps": 30.0}
    )
    return client, ids, asset_id


def _create_pending(client: Any, project_id: UUID, asset_id: UUID, code: str) -> dict[str, Any]:
    """建一个 PENDING Episode。

    不经过 ``ready``：就绪门禁要求真实数据事实（帧数、标定等），与
    "隔离恢复"这条规则无关。``PENDING`` 本身就可以 ``invalidate``。
    """
    created = client.post(
        project_url(project_id, "/episodes"),
        json=episode_payload(
            asset_id,
            code=code,
            start_time_ns=1_000_000_000,
            end_time_ns=2_000_000_000,
        ),
        headers={"Idempotency-Key": f"recover-create-{code}"},
    )
    assert created.status_code == 201, created.text
    return created.json()


def _invalidate(client: Any, project_id: UUID, episode: dict[str, Any]) -> dict[str, Any]:
    response = client.post(
        project_url(project_id, f"/episodes/{episode['episode_id']}/actions/invalidate"),
        json={"reason": "上游数据修正，需重新处理"},
        headers={
            "If-Match": f'"{episode["version"]}"',
            "Idempotency-Key": "recover-invalidate-0001",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_recover_returns_episode_to_pending(episode_api: tuple[Any, ApiIds, UUID]) -> None:
    client, ids, asset_id = episode_api
    episode = _create_pending(client, ids.project_a, asset_id, "EP-RECOVER-001")
    invalidated = _invalidate(client, ids.project_a, episode)
    assert invalidated["status"] == "INVALIDATED"
    assert "recover" in invalidated["allowed_actions"]

    recovered = client.post(
        project_url(ids.project_a, f"/episodes/{episode['episode_id']}/actions/recover"),
        json={"reason": "问题已修复，重新进入流水线"},
        headers={
            "If-Match": f'"{invalidated["version"]}"',
            "Idempotency-Key": "recover-recover-0001",
        },
    )
    assert recovered.status_code == 200, recovered.text
    body = recovered.json()
    assert body["status"] == "PENDING"
    # 恢复后不继承旧失败原因与质检结论——它们描述的是上一次失效。
    assert body["failure_reason"] is None
    assert body["quality_status"] == "NOT_CHECKED"
    assert body["version"] == invalidated["version"] + 1
    # PENDING 不再允许 recover（它没有失效过）。
    assert "recover" not in body["allowed_actions"]


def test_recover_requires_reason(episode_api: tuple[Any, ApiIds, UUID]) -> None:
    client, ids, asset_id = episode_api
    episode = _create_pending(client, ids.project_a, asset_id, "EP-RECOVER-003")
    invalidated = _invalidate(client, ids.project_a, episode)

    response = client.post(
        project_url(ids.project_a, f"/episodes/{episode['episode_id']}/actions/recover"),
        json={"reason": ""},
        headers={
            "If-Match": f'"{invalidated["version"]}"',
            "Idempotency-Key": "recover-noreason-0001",
        },
    )
    assert response.status_code == 422


def test_recover_rejected_from_non_invalidated(
    episode_api: tuple[Any, ApiIds, UUID],
) -> None:
    """``PENDING`` 的 Episode 不能"恢复"——它没有失效过。"""
    client, ids, asset_id = episode_api
    episode = _create_pending(client, ids.project_a, asset_id, "EP-RECOVER-002")

    response = client.post(
        project_url(ids.project_a, f"/episodes/{episode['episode_id']}/actions/recover"),
        json={"reason": "不应生效"},
        headers={
            "If-Match": f'"{episode["version"]}"',
            "Idempotency-Key": "recover-pending-0001",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "state_transition_invalid"
