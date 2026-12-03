"""V61-020 虚拟仿真硬件 Pilot 全链路闭环测试（SO-101 仿真采集 -> 解码 -> 同步分析）。"""

from __future__ import annotations

import shutil
import subprocess
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from app.domain.episodes.sync_analysis import StreamSyncProfile, analyze_stream_sync
from app.domain.episodes.sync_drift import StreamWindow
from app.infrastructure.processing.video_adapter import FfprobeVideoDecoder


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="需要本机安装 ffmpeg 与 ffprobe",
)
def test_simulated_so101_hardware_pilot_closed_loop(tmp_path: Path) -> None:
    """仿真 SO-101 机械臂 + 相机采集 -> MP4 解码 -> 状态流对齐 -> 同步报告。"""
    # 1. 仿真相机采集生成真实 MP4
    cam_mp4 = tmp_path / "sim_so101_cam_wrist.mp4"
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    proc = subprocess.run(  # noqa: S603
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=0.4:size=64x64:rate=25",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(cam_mp4),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr

    # 2. 真实 ffprobe 解码视频流
    class _SimReader:
        def download_to(self, storage_reference: str, target: Path, *, max_bytes: int) -> None:
            data = Path(storage_reference).read_bytes()
            assert len(data) <= max_bytes
            target.write_bytes(data)

    decoder = FfprobeVideoDecoder(_SimReader(), max_object_bytes=10 * 1024 * 1024)
    frames = decoder.decode(asset_id=uuid4(), storage_reference=str(cam_mp4), stream_id="cam_wrist")
    assert len(frames) >= 8
    pts_ns = [
        int(Decimal(str(frame.pts_time)) * Decimal(1_000_000_000))
        for frame in frames
        if frame.pts_time is not None
    ]
    assert len(pts_ns) >= 8

    # 3. 仿真 SO-101 关节状态流（与相机时间戳对齐）与跨模态同步分析
    report = analyze_stream_sync(
        [
            StreamWindow(
                stream_id="cam_wrist",
                start_time_ns=pts_ns[0],
                end_time_ns=pts_ns[-1],
            ),
            StreamWindow(
                stream_id="so101_joints",
                start_time_ns=pts_ns[0] + 1_000_000,
                end_time_ns=pts_ns[-1] + 1_000_000,
            ),
        ],
        {
            "cam_wrist": StreamSyncProfile(declared_frame_count=len(pts_ns)),
            "so101_joints": StreamSyncProfile(declared_frame_count=len(pts_ns)),
        },
    )
    assert len(report.streams) == 2
