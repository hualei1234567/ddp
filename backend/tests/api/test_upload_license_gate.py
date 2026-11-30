"""V61-023：上传入口许可门禁。

与数据源导入的**语义差异**（本测试固定该边界）：
- 数据源导入：许可来自已登记数据源，缺失即"未知"→ 按最严格处理；
- 上传入口：用户直接提交文件，没有登记对象可查，"未声明"是常态。
  因此**只有显式声明**了许可/访问条件/门禁标记时才校验，
  否则要求每个上传都先声明许可，等于对所有既有客户端的破坏性变更。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, make_client
from tests.fakes_s3 import FakeMultipartStorage


@pytest.fixture()
def client(api_db: tuple[sessionmaker[Session], ApiIds]) -> TestClient:
    """带对象存储替身的客户端。

    创建上传会话会真的去 S3 建 multipart——不注入替身时测试会打到真实
    对象存储，在 CI 里表现为 ``503 object_storage_unavailable``。
    本用例只关心许可门禁，与存储实现无关。
    """
    factory, ids = api_db
    return make_client(factory, ids.editor_a, object_storage=FakeMultipartStorage())


def _url(project_id) -> str:
    return f"/api/v1/projects/{project_id}/upload-sessions"


def _payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "original_filename": "sample.mcap",
        "declared_content_type": "application/x-mcap",
        "declared_size_bytes": 16,
        "format_hint": "MCAP",
    }
    payload.update(overrides)
    return payload


def _create(client, project_id, *, key: str = "upload-gate-key", **overrides):
    return client.post(
        _url(project_id),
        json=_payload(**overrides),
        headers={"Idempotency-Key": key},
    )


def test_undeclared_license_is_allowed(
    client: TestClient,
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """未声明任何许可信息：放行（与门禁引入前行为一致）。"""
    _, ids = api_db
    response = _create(client, ids.project_a, key="upload-gate-undeclared")
    assert response.status_code == 201, response.text


def test_gated_source_requires_acknowledgement(
    client: TestClient,
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    _, ids = api_db

    blocked = _create(
        client,
        ids.project_a,
        key="upload-gate-gated",
        license="CC-BY-NC-4.0",
        access_condition="GATED",
    )
    assert blocked.status_code == 422
    # R-12 防泄露：响应体是固定文案，**不**回显领域原文（其中含许可取值）。
    # 门禁原因只进日志与审计，避免把"这个数据源是 GATED"告诉未确认的调用方。
    assert blocked.json()["error"]["code"] == "validation_failed"

    allowed = _create(
        client,
        ids.project_a,
        key="upload-gate-acked",
        license="CC-BY-NC-4.0",
        access_condition="GATED",
        license_acknowledged=True,
    )
    assert allowed.status_code == 201, allowed.text


def test_private_access_requires_acknowledgement(
    client: TestClient,
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    _, ids = api_db
    assert (
        _create(client, ids.project_a, license="MIT", access_condition="PRIVATE").status_code == 422
    )
    assert (
        _create(
            client,
            ids.project_a,
            key="upload-gate-private-acked",
            license="MIT",
            access_condition="PRIVATE",
            license_acknowledged=True,
        ).status_code
        == 201
    )


def test_permissive_public_license_passes_without_acknowledgement(
    client: TestClient,
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    _, ids = api_db
    response = _create(
        client,
        ids.project_a,
        key="upload-gate-permissive",
        license="Apache-2.0",
        access_condition="PUBLIC",
    )
    assert response.status_code == 201, response.text


def test_is_gated_flag_alone_triggers_gate(
    client: TestClient,
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """即使许可宽松，``is_gated=True`` 也必须确认——访问条件与许可是两个维度。"""
    _, ids = api_db
    assert (
        _create(
            client, ids.project_a, license="MIT", access_condition="PUBLIC", is_gated=True
        ).status_code
        == 422
    )


def test_unknown_license_requires_acknowledgement(
    client: TestClient,
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    _, ids = api_db
    # 声明了访问条件但许可为空：按"未知许可"处理，不因宽松访问条件而放行。
    assert (
        _create(
            client, ids.project_a, key="upload-gate-unknown-license", access_condition="PUBLIC"
        ).status_code
        == 422
    )
