"""帧定位提交的服务端权威查帧、重叠与隔离接口回归。"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from app.domain.annotation.errors import DomainValidationError
from app.domain.identity.models import ProjectScope
from app.infrastructure.db.models.episodes import EpisodeModel
from app.infrastructure.db.models.video_frame import VideoFrameModel
from app.infrastructure.repositories.video_frames import SqlVideoFrameRepository
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from tests.api.annotation_support import (
    create_published_schema,
    create_ready_work,
    create_snapshot_set,
    url,
)
from tests.api.conftest import ApiIds, make_client
from tests.api.test_episode_video_frames_api import _seed_episode, _seed_raw_asset


def _seed_frames(factory, ids, code):
    with factory() as session:
        episode = _seed_episode(session, project_id=ids.project_a, actor_id=ids.editor_a, code=code)
        episode_id = episode.id
        episode.scene_labels = ["kitchen"]
        episode.start_time_ns = 1000
        episode.end_time_ns = 2000
        episode.duration_ns = 1000
        episode.manifest_key = f"canonical/{ids.project_a}/{episode_id}/1/manifest.json"
        episode.manifest_sha256 = "sha256:" + "a" * 64
        session.flush()
        asset = _seed_raw_asset(
            session, project_id=ids.project_a, actor_id=ids.editor_a, episode_id=episode_id
        )
        session.add_all(
            VideoFrameModel(
                id=uuid4(),
                project_id=ids.project_a,
                asset_id=asset.id,
                stream_id=stream,
                frame_index=index,
                pts_seconds=Decimal(1050 + index * 10) / Decimal(1_000_000_000),
                timestamp_normalized_seconds=Decimal(1050 + index * 10) / Decimal(1_000_000_000),
                timestamp_raw=str(index),
                time_base="1/1000000000",
                normalize_method="SECONDS_IDENTITY",
                is_keyframe=index == 0,
                decode_status="OK",
                parser_version="test-fixture/1",
                created_at=datetime.now(UTC),
            )
            for stream in ("front", "wrist")
            for index in range(72)
        )
        session.flush()
        for status, quality in (
            ("PROCESSING", "NOT_CHECKED"),
            ("READY", "NOT_CHECKED"),
            ("QUALITY_CHECKING", "PASS"),
            ("ACCEPTED", "PASS"),
        ):
            session.execute(
                update(EpisodeModel)
                .where(EpisodeModel.id == episode_id)
                .values(status=status, quality_status=quality)
            )
        session.commit()
    return episode_id


def _record(episode_id, start, end, stream="front") -> dict[str, object]:
    return {
        "episode_id": str(episode_id),
        "episode_version": 1,
        "frame_span": {"stream_id": stream, "start_frame": start, "end_frame": end},
        "labels": [{"label_key": "action", "value": "PICK"}],
    }


def test_frame_submission_adjacent_overlap_cross_stream_replay_and_fail_closed(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    factory, ids = api_db
    episode_id = _seed_frames(factory, ids, "EP-FRAME-38")
    editor = make_client(factory, ids.editor_a)
    owner = make_client(factory, ids.owner_a)
    schema = create_published_schema(editor, owner, ids.project_a, "schema-frame-38")
    sample = create_snapshot_set(editor, ids.project_a, "sample-frame-38")
    work = create_ready_work(
        editor, owner, ids.project_a, schema, sample, episode_id, ids.editor_a, "task-frame-38"
    )
    endpoint = url(ids.project_a, "/annotation-submissions")
    assignment = work["assignment"]["assignment_id"]

    def create(*records, key=None):
        return editor.post(
            endpoint,
            json={"assignment_id": assignment, "records": list(records)},
            headers={"Idempotency-Key": key} if key else {},
        )

    adjacent = create(
        _record(episode_id, 48, 60), _record(episode_id, 61, 70), key="frame-adjacent"
    )
    assert adjacent.status_code == 201, adjacent.text
    first = adjacent.json()["records"][0]
    assert first["frame_span"] == _record(episode_id, 48, 60)["frame_span"]
    assert first["time_range"] == {"start_time_ns": 1530, "end_time_ns": 1660, "time_domain": "UTC"}
    replay = create(_record(episode_id, 48, 60), _record(episode_id, 61, 70), key="frame-adjacent")
    assert replay.status_code == 201
    assert replay.json()["submission_id"] == adjacent.json()["submission_id"]

    # 现有草稿未终结，不允许另建版本；用独立环境验证拒绝场景。


def test_frame_submission_rejects_shared_missing_mismatch_and_foreign_project(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    factory, ids = api_db
    episode_id = _seed_frames(factory, ids, "EP-FRAME-REJECT")
    with factory() as session:
        with pytest.raises(DomainValidationError, match="不存在"):
            SqlVideoFrameRepository(session, max_span_frames=2048).span_pts(
                ProjectScope(ids.project_b, actor_id=ids.owner_a),
                episode_id=episode_id,
                episode_version=1,
                stream_id="front",
                start_frame=48,
                end_frame=60,
            )
    editor = make_client(factory, ids.editor_a)
    owner = make_client(factory, ids.owner_a)
    schema = create_published_schema(editor, owner, ids.project_a, "schema-frame-reject")
    sample = create_snapshot_set(editor, ids.project_a, "sample-frame-reject")
    work = create_ready_work(
        editor,
        owner,
        ids.project_a,
        schema,
        sample,
        episode_id,
        ids.editor_a,
        "task-frame-reject",
    )
    endpoint = url(ids.project_a, "/annotation-submissions")
    assignment = work["assignment"]["assignment_id"]

    def create(*records):
        return editor.post(endpoint, json={"assignment_id": assignment, "records": list(records)})

    shared = create(_record(episode_id, 48, 60), _record(episode_id, 60, 70))
    assert shared.status_code == 422, shared.text
    missing = create(_record(episode_id, 70, 71))
    assert missing.status_code == 422, missing.text
    mismatched = _record(episode_id, 48, 60)
    mismatched["time_range"] = {"start_time_ns": 1000, "end_time_ns": 1600}
    assert create(mismatched).status_code == 422
    drifted = _record(episode_id, 48, 60)
    drifted["episode_version"] = 2
    assert create(drifted).status_code == 422
    cross_stream = create(_record(episode_id, 48, 60), _record(episode_id, 60, 70, "wrist"))
    assert cross_stream.status_code == 201, cross_stream.text

    # 对跨项目读请求，权限层在读取提交前拒绝。
    foreign = make_client(factory, ids.owner_a).get(
        url(ids.project_b, f"/annotation-submissions/{cross_stream.json()['submission_id']}")
    )
    assert foreign.status_code == 404

    permissive_sample = create_snapshot_set(editor, ids.project_a, "sample-frame-allow")
    permissive = create_ready_work(
        editor,
        owner,
        ids.project_a,
        schema,
        permissive_sample,
        episode_id,
        ids.editor_a,
        "task-frame-allow",
        quality_policy={"temporal_overlap": {"allow_overlap": True}},
    )
    allowed = editor.post(
        endpoint,
        json={
            "assignment_id": permissive["assignment"]["assignment_id"],
            "records": [_record(episode_id, 48, 60), _record(episode_id, 60, 70)],
        },
    )
    assert allowed.status_code == 201, allowed.text

    with factory() as session:
        session.execute(
            update(VideoFrameModel)
            .where(
                VideoFrameModel.project_id == ids.project_a,
                VideoFrameModel.stream_id == "front",
                VideoFrameModel.frame_index == 48,
            )
            .values(timestamp_normalized_seconds=Decimal("0.000001531"))
        )
        session.commit()
    submission_id = cross_stream.json()["submission_id"]
    drifted_submit = editor.post(
        url(ids.project_a, f"/annotation-submissions/{submission_id}/actions/submit"),
        headers={"If-Match": '"1"'},
        json={},
    )
    assert drifted_submit.status_code == 422, drifted_submit.text
