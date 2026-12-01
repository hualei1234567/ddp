"""多流时间同步增强分析只读 API 测试（V61-007）。

验证点：
1. 正常多流对齐与帧推导（DERIVED，有理数无浮点尾差，建议裁剪量应用为 false）；
2. 容忍超限（EXCEEDED，START_OFFSET_EXCEEDED / DURATION_DELTA_EXCEEDED）；
3. 混合时钟域（MIXED，返回 UNKNOWN，无法生成裁剪建议）；
4. 单流情况（SINGLE_STREAM，无同步概念，不可生成校正建议）；
5. 负区间等结构错误（返回 422）；
6. 跨项目隔离验证（非项目成员返回 403 / 404）。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, make_client

_SYNC_ANALYSIS_PATH = "/episodes/time-sync-analysis"


def _url(project_id: Any) -> str:
    return f"/api/v1/projects/{project_id}{_SYNC_ANALYSIS_PATH}"


@pytest.fixture()
def editor(api_db: tuple[sessionmaker[Session], ApiIds]) -> tuple[Any, ApiIds]:
    factory, ids = api_db
    return make_client(factory, ids.editor_a), ids


def test_time_sync_analysis_aligned_streams(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    payload = {
        "streams": [
            {
                "stream_id": "main_cam",
                "start_time_ns": 1_000_000_000,
                "end_time_ns": 2_000_000_000,
                "profile": {
                    "frame_rate": {"num": 30, "den": 1},
                    "declared_frame_count": 30,
                    "clock_source": "PTP",
                    "time_domain": "UTC",
                    "clock_id": "ptp0",
                },
            },
            {
                "stream_id": "wrist_cam",
                "start_time_ns": 1_000_000_000,
                "end_time_ns": 2_000_000_000,
                "profile": {
                    "frame_rate": {"num": 30, "den": 1},
                    "declared_frame_count": 30,
                    "clock_source": "PTP",
                    "time_domain": "UTC",
                    "clock_id": "ptp0",
                },
            },
        ]
    }
    response = client.post(_url(ids.project_a), json=payload)
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["status"] == "ALIGNED"
    assert data["clock_domain_status"] == "CONSISTENT"
    assert data["frame_index_status"] == "DERIVED"
    assert data["drift_status"] == "UNKNOWN"
    assert data["reference_stream_id"] == "main_cam"
    assert data["correction_available"] is True
    assert data["issues"] == []

    streams = {item["stream_id"]: item for item in data["streams"]}
    assert "main_cam" in streams
    assert "wrist_cam" in streams
    wrist = streams["wrist_cam"]
    assert wrist["start_offset_ns"] == 0
    assert wrist["duration_delta_ns"] == 0
    assert wrist["frame_count_derived"] == 30
    assert wrist["start_offset_frames"] == {"numerator": 0, "denominator": 1}
    assert wrist["correction"]["applied"] is False


def test_time_sync_analysis_exceeded_drift(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    payload = {
        "streams": [
            {
                "stream_id": "main",
                "start_time_ns": 0,
                "end_time_ns": 1_000_000_000,
                "profile": {
                    "frame_rate": {"num": 30, "den": 1},
                    "clock_source": "PTP",
                    "time_domain": "UTC",
                },
            },
            {
                "stream_id": "wrist",
                "start_time_ns": 100_000_000,  # 100ms > 默认 40ms
                "end_time_ns": 1_200_000_000,  # 1100ms vs 1000ms -> duration_delta = 100ms
                "profile": {
                    "frame_rate": {"num": 30, "den": 1},
                    "clock_source": "PTP",
                    "time_domain": "UTC",
                },
            },
        ]
    }
    response = client.post(_url(ids.project_a), json=payload)
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["status"] == "EXCEEDED"
    assert "START_OFFSET_EXCEEDED" in data["issues"]
    assert "DURATION_DELTA_EXCEEDED" in data["issues"]
    assert data["correction_available"] is True

    wrist = next(item for item in data["streams"] if item["stream_id"] == "wrist")
    assert wrist["start_offset_ns"] == 100_000_000
    assert wrist["correction"] is not None
    assert wrist["correction"]["trim_start_ns"] == 100_000_000
    assert wrist["correction"]["trim_start_frames"] == 3  # 100ms @ 30fps = 3 帧
    assert wrist["correction"]["frame_aligned"] is True
    assert wrist["correction"]["tail_trim_ns"] == 100_000_000
    assert wrist["correction"]["applied"] is False


def test_time_sync_analysis_mixed_clocks(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    payload = {
        "streams": [
            {
                "stream_id": "main",
                "start_time_ns": 0,
                "end_time_ns": 1_000_000_000,
                "profile": {"clock_source": "PTP", "time_domain": "UTC"},
            },
            {
                "stream_id": "wrist",
                "start_time_ns": 0,
                "end_time_ns": 1_000_000_000,
                "profile": {"clock_source": "NTP", "time_domain": "UTC"},
            },
        ]
    }
    response = client.post(_url(ids.project_a), json=payload)
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["clock_domain_status"] == "MIXED"
    assert data["status"] == "UNKNOWN"
    assert "CLOCK_DOMAIN_MIXED" in data["issues"]
    assert data["correction_available"] is False
    assert data["correction_unavailable_reason"] == "CLOCK_DOMAIN_MIXED"
    assert all(item["correction"] is None for item in data["streams"])


def test_time_sync_analysis_single_stream(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    payload = {
        "streams": [
            {
                "stream_id": "main",
                "start_time_ns": 0,
                "end_time_ns": 1_000_000_000,
                "profile": {"frame_rate": {"num": 30, "den": 1}},
            }
        ]
    }
    response = client.post(_url(ids.project_a), json=payload)
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["status"] == "SINGLE_STREAM"
    assert data["reference_stream_id"] == "main"
    assert data["correction_available"] is False
    assert data["correction_unavailable_reason"] == "ONLY_ONE_STREAM"


def test_time_sync_analysis_invalid_intervals_return_422(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    # start_time_ns >= end_time_ns
    payload = {
        "streams": [
            {
                "stream_id": "bad",
                "start_time_ns": 2_000_000_000,
                "end_time_ns": 1_000_000_000,
            }
        ]
    }
    response = client.post(_url(ids.project_a), json=payload)
    assert response.status_code == 422


def test_time_sync_analysis_project_isolation(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    factory, ids = api_db
    # editor_a 访问 project_b 应该被拒绝 (403 或 404)
    client_a = make_client(factory, ids.editor_a)
    payload = {
        "streams": [
            {
                "stream_id": "main",
                "start_time_ns": 0,
                "end_time_ns": 1_000_000_000,
            }
        ]
    }
    response = client_a.post(_url(ids.project_b), json=payload)
    assert response.status_code in {403, 404}
