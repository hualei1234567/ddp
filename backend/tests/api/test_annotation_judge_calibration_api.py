"""LLM-as-Judge 校准与漂移 API 集成测试（V61-017）。

领域层 ``judge_calibration`` 已有 14 项单测，但**此前没有任何 API 消费方**
——「judge 还准不准」只能靠跑脚本。本测试钉住 API 层的三条不变量：

1. 端点真的可达（路由注册、权限、请求体形状）；
2. 领域语义**原样透出**（``accuracy=null`` ≠ 0 分、``kappa=null`` ≠ 1.0、
   单方 TIE 算错）；
3. 跨项目隔离：非成员被拒绝，不泄露项目内数据。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, make_client

_REPORT_PATH = "/annotation-judge-calibration/report"
_DRIFT_PATH = "/annotation-judge-calibration/drift"


def _url(project_id: Any, suffix: str) -> str:
    return f"/api/v1/projects/{project_id}{suffix}"


def _sample(judge: str, human: str, *, comparable: bool = True) -> dict[str, Any]:
    return {"judge_verdict": judge, "human_verdict": human, "comparable": comparable}


@pytest.fixture()
def editor(api_db: tuple[sessionmaker[Session], ApiIds]) -> tuple[Any, ApiIds]:
    factory, ids = api_db
    return make_client(factory, ids.editor_a), ids


def test_report_returns_accuracy_and_kappa(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    response = client.post(
        _url(ids.project_a, _REPORT_PATH),
        json=[
            _sample("A", "A"),
            _sample("B", "B"),
            _sample("TIE", "TIE"),
            _sample("A", "A"),
        ],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_samples"] == 4
    assert body["comparable_samples"] == 4
    assert body["correct"] == 4
    assert body["accuracy"] == 1.0
    assert body["kappa"] == 1.0
    assert body["is_degenerate"] is False


def test_incomparable_samples_excluded_from_denominator(
    editor: tuple[Any, ApiIds],
) -> None:
    """不可比样本单独计数，不进准确率分母——混进去会让「没判」看起来像「判错」。"""
    client, ids = editor
    response = client.post(
        _url(ids.project_a, _REPORT_PATH),
        json=[
            _sample("A", "A"),
            _sample("A", "B", comparable=False),
        ],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_samples"] == 2
    assert body["comparable_samples"] == 1
    assert body["accuracy"] == 1.0


def test_one_sided_tie_counts_as_wrong(editor: tuple[Any, ApiIds]) -> None:
    """judge 判 TIE、人工判 A 算错——宁可保守，不把模糊判决算成正确。"""
    client, ids = editor
    response = client.post(_url(ids.project_a, _REPORT_PATH), json=[_sample("TIE", "A")])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["correct"] == 0
    assert body["accuracy"] == 0.0


def test_degenerate_single_class_has_null_kappa(editor: tuple[Any, ApiIds]) -> None:
    """judge 全判 A、人工也全 A：准确率 1.0 但 kappa 是 0/0，必须返回 null。"""
    client, ids = editor
    response = client.post(
        _url(ids.project_a, _REPORT_PATH),
        json=[_sample("A", "A")] * 10,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["accuracy"] == 1.0
    assert body["kappa"] is None
    assert body["is_degenerate"] is True


def test_empty_report_returns_null_metrics(editor: tuple[Any, ApiIds]) -> None:
    """空输入：accuracy 与 kappa 都是 null（不是 0 分）。"""
    client, ids = editor
    response = client.post(_url(ids.project_a, _REPORT_PATH), json=[])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_samples"] == 0
    assert body["accuracy"] is None
    assert body["kappa"] is None
    assert body["is_degenerate"] is False


def test_drift_insufficient_data_still_reports_metrics(
    editor: tuple[Any, ApiIds],
) -> None:
    """样本不足时不下结论，但已算出的指标照实给出——两者不能混为一谈。"""
    client, ids = editor
    baseline = [_sample("A", "A"), _sample("B", "B"), _sample("A", "B")]
    current = [_sample("A", "B"), _sample("B", "A"), _sample("A", "A")]
    response = client.post(
        _url(ids.project_a, _DRIFT_PATH),
        params={"min_samples": 20},
        json={"baseline": baseline, "current": current},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verdict"] == "INSUFFICIENT_DATA"
    assert body["baseline"]["total_samples"] == 3
    assert any("可比样本不足" in reason for reason in body["reasons"])


def test_drift_detects_kappa_drop(editor: tuple[Any, ApiIds]) -> None:
    """基线几乎全对、当前一半判错 → kappa 显著下降 → DRIFTED。"""
    client, ids = editor
    baseline = [_sample("A", "A")] * 20 + [_sample("B", "B")] * 20
    current = [_sample("A", "A")] * 10 + [_sample("A", "B")] * 10 + [_sample("B", "B")] * 20
    response = client.post(
        _url(ids.project_a, _DRIFT_PATH),
        params={"min_samples": 20},
        json={"baseline": baseline, "current": current},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verdict"] == "DRIFTED"
    assert body["kappa_delta"] is not None and body["kappa_delta"] < 0


def test_drift_stable_within_threshold(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    samples = [_sample("A", "A")] * 20 + [_sample("B", "B")] * 20
    response = client.post(
        _url(ids.project_a, _DRIFT_PATH),
        params={"min_samples": 20},
        json={"baseline": samples, "current": samples},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verdict"] == "STABLE"
    assert body["kappa_delta"] == 0.0


def test_rejects_invalid_verdict_value(editor: tuple[Any, ApiIds]) -> None:
    """非法判决取值由 Pydantic 拦下（422），不进领域层。"""
    client, ids = editor
    response = client.post(
        _url(ids.project_a, _REPORT_PATH),
        json=[_sample("X", "A")],
    )
    assert response.status_code == 422


def test_rejects_extra_fields(editor: tuple[Any, ApiIds]) -> None:
    """``extra="forbid"``：拼错的字段名必须报错，不能静默忽略。"""
    client, ids = editor
    response = client.post(
        _url(ids.project_a, _REPORT_PATH),
        json=[{**_sample("A", "A"), "judge_verdcit": "B"}],
    )
    assert response.status_code == 422


def test_cross_project_member_is_rejected(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """非项目成员（outsider）不能调用——跨项目隔离由 ``scope`` 强制。"""
    factory, ids = api_db
    outsider = make_client(factory, ids.outsider)
    response = outsider.post(
        _url(ids.project_a, _REPORT_PATH),
        json=[_sample("A", "A")],
    )
    assert response.status_code == 403, response.text
