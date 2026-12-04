"""真实 Episode 多视角媒体清单 API。"""

from __future__ import annotations

from uuid import UUID

from app.infrastructure.db.models.ingestion import RawAssetModel
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, make_client
from tests.api.ddp310_support import episode_payload, project_url, seed_valid_asset
from tests.fakes_s3 import FakeMultipartStorage


def _make_video_assets(
    factory: sessionmaker[Session],
    project_id: UUID,
    actor_id: UUID,
) -> list[UUID]:
    views = (
        ("cam_head", "主视角", "observation.images.cam_high"),
        ("cam_wrist_left", "左腕", "observation.images.cam_left_wrist"),
        ("cam_wrist_right", "右腕", "observation.images.cam_right_wrist"),
        ("cam_third_person", "全局", "observation.images.cam_low"),
    )
    asset_ids: list[UUID] = []
    for camera_id, label, hf_key in views:
        asset_id = seed_valid_asset(
            factory,
            project_id,
            actor_id,
            label=f"{camera_id}-video",
            size_bytes=1024 * 1024,
            metadata={
                "camera_id": camera_id,
                "camera_label": label,
                "source_dataset": "lerobot/aloha_static_coffee",
                "hf_video_key": hf_key,
                "real_robot": True,
                "fps": 30.0,
                "duration_seconds": 15.07,
            },
        )
        with factory() as session:
            session.execute(
                update(RawAssetModel)
                .where(RawAssetModel.id == asset_id)
                .values(
                    original_filename=f"{camera_id}.mp4",
                    content_type="video/mp4",
                    format="MP4",
                )
            )
            session.commit()
        asset_ids.append(asset_id)
    return asset_ids


def test_lists_real_multiview_streams_with_project_isolation(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    factory, ids = api_db
    storage = FakeMultipartStorage()
    client = make_client(factory, ids.editor_a, object_storage=storage)
    asset_ids = _make_video_assets(factory, ids.project_a, ids.editor_a)
    response = client.post(
        project_url(ids.project_a, "/episodes"),
        json=episode_payload(
            asset_ids[0],
            code="EP-REAL-MULTIVIEW-001",
            raw_asset_ids=[str(asset_id) for asset_id in asset_ids],
        ),
        headers={"Idempotency-Key": "real-multiview-episode-001"},
    )
    assert response.status_code == 201, response.text
    episode_id = response.json()["episode_id"]
    streams = client.get(project_url(ids.project_a, f"/episodes/{episode_id}/camera-streams"))
    assert streams.status_code == 200, streams.text
    body = streams.json()
    assert body["episode_id"] == episode_id
    assert body["source_dataset"] == "lerobot/aloha_static_coffee"
    assert body["fps"] == 30.0
    assert len(body["streams"]) == 4
    assert {item["camera_id"] for item in body["streams"]} == {
        "cam_head",
        "cam_wrist_left",
        "cam_wrist_right",
        "cam_third_person",
    }
    assert all(item["stream_path"].startswith("https://fake-s3.test/") for item in body["streams"])

    other = make_client(factory, ids.owner_a, object_storage=FakeMultipartStorage())
    cross_project = other.get(project_url(ids.project_b, f"/episodes/{episode_id}/camera-streams"))
    assert cross_project.status_code == 404
