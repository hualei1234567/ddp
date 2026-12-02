"""TrainingRun 维度多模态血缘 API 测试（V61-022）。"""

from __future__ import annotations

from uuid import uuid4

from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, make_client


def test_training_run_lineage_empty_and_isolation(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    factory, ids = api_db
    run_id = uuid4()

    client_a = make_client(factory, ids.viewer_a)
    resp = client_a.get(f"/api/v1/projects/{ids.project_a}/training-runs/{run_id}/lineage")
    assert resp.status_code == 200
    body = resp.json()
    assert body["direction"] == "reverse"
    assert body["items"] == []

    # 跨项目隔离
    resp_forbidden = client_a.get(
        f"/api/v1/projects/{ids.project_b}/training-runs/{run_id}/lineage"
    )
    assert resp_forbidden.status_code in {403, 404}
