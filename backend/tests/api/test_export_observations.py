"""V61-006：图像帧索引 → 导出产物 ``meta/observations.jsonl`` 的端到端测试。

为什么需要这条测试：投影实现（``ddp_data.canonical.image_observation``）
早已存在且有单测，但**没有任何消费方**——属于典型的"能力空转"。
本测试走完整链路：真实 SQLite 的 ``video_frames`` 行 → 导出 Worker →
对象存储里的 NDJSON 产物，断言：
1. 每一帧都投影成一条 Canonical Observation，``payload_ref`` 指回源视频帧号；
2. 缺时间戳的帧**不伪造**观测，而是出现在 ``observation_skipped_frames`` 里；
3. 没有帧索引的数据集不产出该文件（不凭空多一个空文件）；
4. 产物确定：相同输入两次导出 Hash 相同。
"""

from __future__ import annotations

import json
from uuid import UUID

from app.infrastructure.db.models.video_frame import VideoFrameModel
from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, make_client
from tests.api.dataset_support import url
from tests.api.export_support import (
    FakeExportStorage,
    build_frozen_version,
    export_payload,
    run_export_worker,
)


def _seed_frames(
    factory: sessionmaker[Session],
    *,
    project_id: UUID,
    episode_ids: list[UUID],
    frames_per_episode: int = 3,
) -> None:
    """给每个 Episode 的 PRIMARY 资产写入 ``video_frames`` 行。

    第 0 帧故意**不给任何时间戳**：它必须被跳过并如实上报，而不是被
    投影成一条 ``timestamp_ns=None`` 的伪造观测。
    """
    from app.infrastructure.db.models.episodes import EpisodeRawAssetModel

    with factory() as session:
        links = session.query(EpisodeRawAssetModel).filter(
            EpisodeRawAssetModel.project_id == project_id,
            EpisodeRawAssetModel.episode_id.in_(episode_ids),
        )
        for link in links:
            for index in range(frames_per_episode):
                session.add(
                    VideoFrameModel(
                        project_id=project_id,
                        asset_id=link.asset_id,
                        stream_id="camera_front",
                        frame_index=index,
                        pts_seconds=None if index == 0 else index / 30,
                        timestamp_normalized_seconds=None if index == 0 else index / 30,
                        width=640,
                        height=480,
                        pixel_format="rgb24",
                        codec="h264",
                        is_keyframe=index == 0,
                        decode_status="OK",
                        parser_version="ffprobe/6.0",
                    )
                )
        session.commit()


def test_export_writes_observation_index_from_video_frames(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    factory, ids = api_db
    ctx = build_frozen_version(factory, ids)
    episode_ids = [UUID(str(value)) for value in ctx["episodes"]]
    _seed_frames(factory, project_id=ids.project_a, episode_ids=episode_ids)

    storage = FakeExportStorage()
    editor = make_client(factory, ids.editor_a, object_storage=storage)
    created = editor.post(
        url(ids.project_a, "/exports"),
        json=export_payload(ctx["version_id"]),
        headers={"Idempotency-Key": "export-obs-0001"},
    )
    assert created.status_code == 202, created.text
    result = run_export_worker(factory, storage)
    assert result.status == "PUBLISHED", result.error

    detail = editor.get(url(ids.project_a, f"/exports/{result.job_id}")).json()
    prefix = detail["output_prefix"]

    # 1) 每集 3 帧，其中 1 帧无时间戳 → 每集 2 条观测
    observation_key = f"{prefix}meta/observations.jsonl"
    assert observation_key in storage.objects, sorted(storage.objects)
    rows = [
        json.loads(line) for line in storage.objects[observation_key].decode("utf-8").splitlines()
    ]
    assert len(rows) == len(episode_ids) * 2
    for row in rows:
        assert row["observation_type"] == "image"
        assert row["stream_id"] == "camera_front"
        assert row["frame_index"] in {1, 2}
        # payload_ref 指回源视频的具体帧号，而不是假装像素已物化
        assert row["payload_ref"].endswith(f"#frame={row['frame_index']}")
        assert row["payload_ref"].startswith("raw/")
        assert row["shape"] == [480, 640, 3]
        assert row["timestamp_ns"] is not None
        assert row["valid"] is True

    # 2) 缺时间戳的帧如实上报，不伪造
    info = json.loads(storage.objects[f"{prefix}meta/info.json"].decode("utf-8"))
    assert info["frame_level_mapping"] is True
    assert info["observation_count"] == len(rows)
    assert len(info["observation_skipped_frames"]) == len(episode_ids)
    assert {item["frame_index"] for item in info["observation_skipped_frames"]} == {0}

    # 3) 确定性：相同输入两次导出得到相同产物 Hash
    second = editor.post(
        url(ids.project_a, "/exports"),
        json=export_payload(ctx["version_id"]),
        headers={"Idempotency-Key": "export-obs-0002"},
    )
    assert second.status_code == 202, second.text
    second_result = run_export_worker(factory, storage)
    assert second_result.status == "PUBLISHED", second_result.error
    second_detail = editor.get(url(ids.project_a, f"/exports/{second_result.job_id}")).json()
    second_rows = [
        json.loads(line)
        for line in storage.objects[f"{second_detail['output_prefix']}meta/observations.jsonl"]
        .decode("utf-8")
        .splitlines()
    ]
    assert second_rows == rows


def test_dataset_without_frames_has_no_observation_artifact(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """没有帧索引的数据集不得凭空多出一个空文件，且如实声明未做帧级映射。"""
    factory, ids = api_db
    ctx = build_frozen_version(factory, ids)
    storage = FakeExportStorage()
    editor = make_client(factory, ids.editor_a, object_storage=storage)

    created = editor.post(
        url(ids.project_a, "/exports"),
        json=export_payload(ctx["version_id"]),
        headers={"Idempotency-Key": "export-obs-noframe"},
    )
    assert created.status_code == 202, created.text
    result = run_export_worker(factory, storage)
    assert result.status == "PUBLISHED", result.error

    detail = editor.get(url(ids.project_a, f"/exports/{result.job_id}")).json()
    prefix = detail["output_prefix"]
    assert f"{prefix}meta/observations.jsonl" not in storage.objects
    info = json.loads(storage.objects[f"{prefix}meta/info.json"].decode("utf-8"))
    assert info["frame_level_mapping"] is False
    assert info["observation_count"] == 0
