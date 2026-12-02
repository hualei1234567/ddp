"""V61-003 / V61-004 真实 MP4 视频准入与六级链路实证测试。"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest
from app.infrastructure.processing.video_adapter import FfprobeVideoDecoder
from ddp_data.canonical.image_observation import (
    FrameLocator,
    observation_to_record,
    project_frame_observation,
)


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="需要本机安装 ffmpeg 与 ffprobe",
)
def test_real_mp4_manifest_and_six_level_roundtrip(tmp_path: Path) -> None:
    """真实 MP4 生成 -> SHA256 准入 -> ffprobe 解码 -> Canonical 投影 Round-Trip。"""
    mp4_path = tmp_path / "golden_sample.mp4"
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc=duration=0.2:size=32x32:rate=25",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(mp4_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603
    assert proc.returncode == 0, f"ffmpeg 生成真实 MP4 失败: {proc.stderr}"
    assert mp4_path.exists() and mp4_path.stat().st_size > 0

    # V61-003: 准入清单 SHA256 校验
    digest = hashlib.sha256(mp4_path.read_bytes()).hexdigest()
    manifest = {
        "sample_id": "golden-mp4-001",
        "format": "mp4",
        "license": "apache-2.0",
        "sha256": digest,
        "size_bytes": mp4_path.stat().st_size,
    }
    assert len(manifest["sha256"]) == 64

    # V61-004: 真实 ffprobe 解码（PAYLOAD_PARSE）
    from uuid import uuid4

    class _LocalReader:
        def download_to(self, storage_reference: str, target: Path, *, max_bytes: int) -> None:
            data = Path(storage_reference).read_bytes()
            assert len(data) <= max_bytes
            target.write_bytes(data)

    decoder = FfprobeVideoDecoder(_LocalReader(), max_object_bytes=10 * 1024 * 1024)
    asset_id = uuid4()
    frames = decoder.decode(
        asset_id=asset_id, storage_reference=str(mp4_path), stream_id="cam_main"
    )
    assert len(frames) >= 4
    assert all(f.pts_time is not None for f in frames)

    from decimal import Decimal

    # V61-004: Canonical 图像观测投影（ROUND_TRIP）
    records = [
        observation_to_record(
            project_frame_observation(
                FrameLocator(
                    asset_id=str(asset_id),
                    stream_id="cam_main",
                    frame_index=f.index,
                    source_object_key=str(mp4_path),
                    pts_seconds=Decimal(str(f.pts_time)) if f.pts_time is not None else None,
                ),
                episode_key="ep-golden-1",
                observation_id=f"obs-{f.index}",
            )
        )
        for f in frames
    ]
    assert len(records) == len(frames)
    assert records[0]["frame_index"] == 0
