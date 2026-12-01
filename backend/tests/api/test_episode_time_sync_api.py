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


def test_episode_time_sync_report_empty_returns_422(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    from uuid import uuid4

    factory, ids = api_db
    client = make_client(factory, ids.viewer_a)
    response = client.get(f"/api/v1/projects/{ids.project_a}/episodes/{uuid4()}/time-sync-report")
    assert response.status_code == 422


def test_episode_time_sync_report_aggregates_db_frames(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    from datetime import UTC, datetime
    from decimal import Decimal
    from uuid import uuid4

    from app.infrastructure.db.models.episodes import EpisodeRawAssetModel
    from app.infrastructure.db.models.video_frame import VideoFrameModel
    from sqlalchemy import text

    factory, ids = api_db
    episode_id = uuid4()
    asset_id = uuid4()
    now = datetime.now(UTC)

    with factory() as session:
        session.execute(text("PRAGMA foreign_keys = OFF"))
        session.add(
            EpisodeRawAssetModel(
                project_id=ids.project_a,
                episode_id=episode_id,
                asset_id=asset_id,
                role="PRIMARY",
                sha256_snapshot="sha256:" + "0" * 64,
                size_bytes_snapshot=1024,
            )
        )
        # 写入两路视频流：cam_top (0.0 -> 1.0s), cam_wrist (0.005 -> 1.005s)
        for idx, ts in enumerate((Decimal("0.000000"), Decimal("1.000000"))):
            session.add(
                VideoFrameModel(
                    id=uuid4(),
                    project_id=ids.project_a,
                    asset_id=asset_id,
                    stream_id="cam_top",
                    frame_index=idx,
                    pts_seconds=ts,
                    timestamp_normalized_seconds=ts,
                    normalize_method="pts_direct",
                    is_keyframe=(idx == 0),
                    decode_status="OK",
                    parser_version="ffprobe/1.0",
                    created_at=now,
                )
            )
        for idx, ts in enumerate((Decimal("0.005000"), Decimal("1.005000"))):
            session.add(
                VideoFrameModel(
                    id=uuid4(),
                    project_id=ids.project_a,
                    asset_id=asset_id,
                    stream_id="cam_wrist",
                    frame_index=idx,
                    pts_seconds=ts,
                    timestamp_normalized_seconds=ts,
                    normalize_method="pts_direct",
                    is_keyframe=(idx == 0),
                    decode_status="OK",
                    parser_version="ffprobe/1.0",
                    created_at=now,
                )
            )
        session.commit()

    client = make_client(factory, ids.viewer_a)
    response = client.get(
        f"/api/v1/projects/{ids.project_a}/episodes/{episode_id}/time-sync-report"
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["streams"]) == 2
    assert {s["stream_id"] for s in body["streams"]} == {"cam_top", "cam_wrist"}


_CROSS_MODAL_PATH = "/episodes/cross-modal-sync-error"


def _cross_url(project_id: Any) -> str:
    return f"/api/v1/projects/{project_id}{_CROSS_MODAL_PATH}"


def test_cross_modal_sync_error_aligned(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    # 3 帧，每帧 100ms，video 相对 state 恒定超前 2ms
    payload = {
        "video_timestamps_ns": [102_000_000, 202_000_000, 302_000_000],
        "state_timestamps_ns": [100_000_000, 200_000_000, 300_000_000],
        "pairing_mode": "INDEX",
    }
    response = client.post(_cross_url(ids.project_a), json=payload)
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["status"] == "ALIGNED"
    assert data["paired_count"] == 3
    assert data["min_abs_error_ns"] == 2_000_000
    assert data["max_abs_error_ns"] == 2_000_000
    assert data["mean_abs_error_ns"] == 2_000_000.0
    assert data["p50_abs_error_ns"] == 2_000_000
    assert data["p95_abs_error_ns"] == 2_000_000
    assert data["p99_abs_error_ns"] == 2_000_000
    assert data["mean_signed_error_ns"] == 2_000_000.0
    assert data["drift_slope_ppm"] == 0.0
    assert data["issues"] == []


def test_cross_modal_sync_error_exceeded_with_drift(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    # 误差线性增长：0ms, 30ms, 60ms (> 40ms 默认阈值)
    payload = {
        "video_timestamps_ns": [0, 1_030_000_000, 2_060_000_000],
        "state_timestamps_ns": [0, 1_000_000_000, 2_000_000_000],
    }
    response = client.post(_cross_url(ids.project_a), json=payload)
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["status"] == "EXCEEDED"
    assert "ERROR_EXCEEDED" in data["issues"]
    assert data["max_abs_error_ns"] == 60_000_000
    assert data["drift_slope_ppm"] is not None
    assert data["drift_slope_ppm"] > 0


def test_cross_modal_sync_error_unknown_on_empty_or_mismatch(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    resp_empty = client.post(
        _cross_url(ids.project_a),
        json={"video_timestamps_ns": [], "state_timestamps_ns": [0]},
    )
    assert resp_empty.status_code == 200
    assert resp_empty.json()["status"] == "UNKNOWN"
    assert "NO_SAMPLES" in resp_empty.json()["issues"]

    resp_mismatch = client.post(
        _cross_url(ids.project_a),
        json={"video_timestamps_ns": [0, 100], "state_timestamps_ns": [0]},
    )
    assert resp_mismatch.status_code == 200
    assert resp_mismatch.json()["status"] == "UNKNOWN"
    assert "LENGTH_MISMATCH" in resp_mismatch.json()["issues"]


def test_cross_modal_sync_error_nearest_mode(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    payload = {
        "video_timestamps_ns": [10_000_000, 110_000_000],
        "state_timestamps_ns": [0, 12_000_000, 108_000_000, 200_000_000],
        "pairing_mode": "NEAREST",
    }
    response = client.post(_cross_url(ids.project_a), json=payload)
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["status"] == "ALIGNED"
    assert data["pairing_mode"] == "NEAREST"
    assert data["paired_count"] == 2
    assert data["max_abs_error_ns"] == 2_000_000
