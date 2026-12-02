"""V61-009 200 demos Pipeline 基准测试（真实帧投影与时间同步聚合链路）。"""

from __future__ import annotations

import time
from decimal import Decimal

from app.domain.episodes.sync_analysis import StreamSyncProfile, analyze_stream_sync
from app.domain.episodes.sync_drift import StreamWindow
from ddp_data.canonical.image_observation import (
    FrameLocator,
    observation_to_record,
    project_frame_observation,
)


def test_pipeline_200_demos_benchmark() -> None:
    """200 demos × 10 帧（2000 帧）真实投影 + 多流同步分析基准，验证吞吐与正确性。"""
    demo_count = 200
    frames_per_demo = 10
    total_records = 0

    t0 = time.perf_counter()
    for demo_idx in range(demo_count):
        ep_key = f"ep-bench-{demo_idx:04d}"
        asset_id = f"asset-{demo_idx:04d}"
        for frame_idx in range(frames_per_demo):
            obs = project_frame_observation(
                FrameLocator(
                    asset_id=asset_id,
                    stream_id="cam_main",
                    frame_index=frame_idx,
                    source_object_key=f"s3://bench/{ep_key}.mp4",
                    pts_seconds=Decimal(frame_idx) * Decimal("0.04"),
                ),
                episode_key=ep_key,
                observation_id=f"{ep_key}:cam_main:{frame_idx}",
            )
            rec = observation_to_record(obs)
            assert rec["frame_index"] == frame_idx
            total_records += 1

        report = analyze_stream_sync(
            [
                StreamWindow(stream_id="cam_main", start_time_ns=0, end_time_ns=360_000_000),
                StreamWindow(
                    stream_id="cam_wrist", start_time_ns=2_000_000, end_time_ns=362_000_000
                ),
            ],
            {
                "cam_main": StreamSyncProfile(declared_frame_count=frames_per_demo),
                "cam_wrist": StreamSyncProfile(declared_frame_count=frames_per_demo),
            },
        )
        assert len(report.streams) == 2

    elapsed = time.perf_counter() - t0
    assert total_records == demo_count * frames_per_demo
    assert elapsed < 10.0, f"200 demos 基准耗时过长: {elapsed:.2f}s"
