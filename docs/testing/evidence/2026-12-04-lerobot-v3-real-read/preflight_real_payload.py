"""将真实本地 LeRobot v3 Episode 0 送入 DDP 既有预检。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "data-platform"))
sys.path.insert(0, str(ROOT / "backend"))

from app.application.processing.lerobot_v3_preflight import (  # noqa: E402
    V3VideoFileEvidence,
    preflight_v3_episode,
)

REVISION = "87301a2d2e99340e2010c9ef0f1d8e780b08aaf9"
REPO_ID = "lerobot/droid_100"


def file_sha(path: Path) -> str:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return f"sha256:{digest}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root

    info_path = root / "meta/info.json"
    episodes_path = root / "meta/episodes/chunk-000/file-000.parquet"
    data_path = root / "data/chunk-000/file-000.parquet"
    info = json.loads(info_path.read_text())
    episodes = pq.read_table(episodes_path)
    episode = episodes.slice(0, 1).to_pylist()[0]
    data = pq.read_table(data_path)
    episode_data = data.filter(pc.equal(data["episode_index"], 0))
    video_files = []
    for stream_id, feature in info["features"].items():
        if feature.get("dtype") != "video":
            continue
        video_path = root / f"videos/{stream_id}/chunk-000/file-000.mp4"
        video_files.append(
            V3VideoFileEvidence(
                stream_id=stream_id,
                path=f"videos/{stream_id}/chunk-000/file-000.mp4",
                size_bytes=video_path.stat().st_size,
                sha256=file_sha(video_path),
                actual_frame_count=episode_data.num_rows,
                first_pts_ns=0,
                last_pts_ns=11_000_000_000,
            )
        )

    report = preflight_v3_episode(
        repo_id=REPO_ID,
        revision=REVISION,
        license="MIT",
        is_gated=False,
        info=info,
        info_sha256=file_sha(info_path),
        episode=episode,
        episode_parquet_path="meta/episodes/chunk-000/file-000.parquet",
        episode_parquet_sha256=file_sha(episodes_path),
        episode_parquet_size_bytes=episodes_path.stat().st_size,
        episode_metadata_row_count=episodes.num_rows,
        data_frame_row_count=episode_data.num_rows,
        video_files=video_files,
    )
    print(
        json.dumps(
            {
                "status": report.status,
                "repo_id": report.repo_id,
                "revision": report.revision,
                "data_frame_row_count": report.data_frame_row_count,
                "video_streams": [item.stream_id for item in report.video_files],
                "time_alignment_manifest": report.time_alignment_manifest,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
