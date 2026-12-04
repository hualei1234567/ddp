"""LeRobot v3 元数据/文件预检测试。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from app.application.processing.lerobot_v3_preflight import (
    LeRobotV3PreflightError,
    V3VideoFileEvidence,
    preflight_v3_episode,
)

_FIXTURE = Path(__file__).parents[1] / "fixtures/public/lerobot-droid-100/episode-000000.json"
_REVISION = "87301a2d2e99340e2010c9ef0f1d8e780b08aaf9"
_HASH = "sha256:" + "a" * 64


def _source() -> dict[str, object]:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def _evidence(source: dict[str, object]) -> tuple[V3VideoFileEvidence, ...]:
    info = source["info"]
    features = info["features"]  # type: ignore[index]
    return tuple(
        V3VideoFileEvidence(
            stream_id=stream_id,
            path=f"videos/{stream_id}/chunk-000/file-000.mp4",
            size_bytes=1024,
            sha256=_HASH,
            actual_frame_count=166,
            first_pts_ns=0,
            last_pts_ns=11_066_667_000,
        )
        for stream_id, feature in features.items()
        if feature.get("dtype") == "video"
    )


def test_public_droid_fixture_passes_v3_preflight() -> None:
    source = _source()
    report = preflight_v3_episode(
        repo_id="lerobot/droid_100",
        revision=_REVISION,
        license="MIT",
        is_gated=False,
        info=source["info"],
        info_sha256=_HASH,
        episode=source["episode"],
        episode_parquet_path="meta/episodes/chunk-000/file-000.parquet",
        episode_parquet_sha256=_HASH,
        episode_parquet_size_bytes=2048,
        episode_metadata_row_count=4,
        data_frame_row_count=166,
        video_files=_evidence(source),
    )

    # fixture 只证明预检规则，未执行官方 LeRobot reader，不得宣称 READY。
    assert report.status == "UNVERIFIED"
    assert len(report.video_files) == 3
    assert report.episode_metadata_row_count == 4
    assert report.data_frame_row_count == 166
    assert report.time_alignment_manifest["time_unit"] == "ns"


def test_preflight_rejects_server_count_mismatch() -> None:
    source = _source()
    evidence = list(_evidence(source))
    evidence[0] = V3VideoFileEvidence(
        stream_id=evidence[0].stream_id,
        path=evidence[0].path,
        size_bytes=evidence[0].size_bytes,
        sha256=evidence[0].sha256,
        actual_frame_count=165,
        first_pts_ns=evidence[0].first_pts_ns,
        last_pts_ns=evidence[0].last_pts_ns,
    )

    with pytest.raises(LeRobotV3PreflightError) as error:
        preflight_v3_episode(
            repo_id="lerobot/droid_100",
            revision=_REVISION,
            license="MIT",
            is_gated=False,
            info=source["info"],
            info_sha256=_HASH,
            episode=source["episode"],
            episode_parquet_path="meta/episodes/chunk-000/file-000.parquet",
            episode_parquet_sha256=_HASH,
            episode_parquet_size_bytes=2048,
            episode_metadata_row_count=4,
            data_frame_row_count=166,
            video_files=tuple(evidence),
        )

    assert error.value.code == "frame_count_mismatch"


def test_preflight_applies_registered_video_size_limit() -> None:
    source = _source()

    with pytest.raises(LeRobotV3PreflightError) as error:
        preflight_v3_episode(
            repo_id="lerobot/droid_100",
            revision=_REVISION,
            license="MIT",
            is_gated=False,
            info=source["info"],
            info_sha256=_HASH,
            episode=source["episode"],
            episode_parquet_path="meta/episodes/chunk-000/file-000.parquet",
            episode_parquet_sha256=_HASH,
            episode_parquet_size_bytes=2048,
            episode_metadata_row_count=4,
            data_frame_row_count=166,
            video_files=_evidence(source),
            max_video_file_bytes=512,
        )

    assert error.value.code == "video_file_exceeds_limit"


def test_preflight_rejects_mutable_revision() -> None:
    source = _source()

    with pytest.raises(LeRobotV3PreflightError) as error:
        preflight_v3_episode(
            repo_id="lerobot/droid_100",
            revision="main",
            license="MIT",
            is_gated=False,
            info=source["info"],
            info_sha256=_HASH,
            episode=source["episode"],
            episode_parquet_path="meta/episodes/chunk-000/file-000.parquet",
            episode_parquet_sha256=_HASH,
            episode_parquet_size_bytes=2048,
            episode_metadata_row_count=4,
            data_frame_row_count=166,
            video_files=_evidence(source),
        )

    assert error.value.code == "revision_not_immutable"


def test_preflight_does_not_round_sub_nanosecond_manifest() -> None:
    source = _source()
    episode = copy.deepcopy(source["episode"])
    episode["videos/observation.images.wrist_image_left/from_timestamp"] = 0.0000000001

    with pytest.raises(LeRobotV3PreflightError) as error:
        preflight_v3_episode(
            repo_id="lerobot/droid_100",
            revision=_REVISION,
            license="MIT",
            is_gated=False,
            info=source["info"],
            info_sha256=_HASH,
            episode=episode,
            episode_parquet_path="meta/episodes/chunk-000/file-000.parquet",
            episode_parquet_sha256=_HASH,
            episode_parquet_size_bytes=2048,
            episode_metadata_row_count=4,
            data_frame_row_count=166,
            video_files=_evidence(source),
        )

    assert error.value.code == "lerobot_metadata_invalid"
