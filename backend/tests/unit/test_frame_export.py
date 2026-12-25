"""FRAMES 导出装配器测试：覆盖 fail-closed 与旧路径兼容。"""

from __future__ import annotations

import json
from dataclasses import replace
from uuid import UUID

import pytest
from app.application.datasets.frame_artifact_reader import (
    FrameArtifactNoBindingError,
    FrameArtifactReadResult,
    TemporalProvenanceStatus,
)
from app.application.datasets.frame_export import (
    FrameExportAssemblyError,
    assemble_frame_export,
)
from app.domain.datasets.enums import Split
from app.domain.datasets.exporting import ExportArtifactSpec
from app.domain.identity.models import ProjectScope

from tests.unit.test_export_domain import make_item, make_job


class Reader:
    def __init__(
        self,
        results: dict[UUID, FrameArtifactReadResult],
        errors: dict[UUID, Exception] | None = None,
    ):
        self.results = results
        self.errors = errors or {}

    def read(self, scope: ProjectScope, subject):  # type: ignore[no-untyped-def]
        episode_id = subject.episode_id
        error = self.errors.get(episode_id)
        if error is not None:
            raise error
        return self.results[episode_id]


def _result(episode_id: UUID, *, fps: float | None = 20.0) -> FrameArtifactReadResult:
    return FrameArtifactReadResult(
        episode_id=episode_id,
        artifact_id=UUID(int=900 + episode_id.int),
        demo_index=0,
        source_object_key=f"processing/{episode_id}.ndjson",
        source_sha256="a" * 64,
        frames=(
            {"observation": [0.1, 0.2], "action": [1.0], "timestamp": 0.0},
            {"observation": [0.2, 0.3], "action": [1.1], "timestamp": 0.05},
        ),
        fps=fps,
        fps_provenance=(
            TemporalProvenanceStatus.VERIFIED_EXPLICIT
            if fps is not None
            else TemporalProvenanceStatus.UNVERIFIED
        ),
        timestamp_provenance=TemporalProvenanceStatus.VERIFIED_SOURCE_TIMESTAMP,
    )


def _base_artifacts() -> tuple[ExportArtifactSpec, ...]:
    return (
        ExportArtifactSpec(
            path="meta/info.json",
            data=json.dumps({"ddp": {"loadable_scope": "METADATA_ONLY"}}).encode(),
            content_type="application/json",
        ),
        ExportArtifactSpec(
            path="ddp/sidecar.json",
            data=json.dumps({"loadable_scope": "METADATA_ONLY"}).encode(),
            content_type="application/json",
            sidecar=True,
        ),
    )


def test_no_bindings_keep_metadata_only_path() -> None:
    item = make_item(0, Split.TRAIN)
    reader = Reader({}, {item.episode_id: FrameArtifactNoBindingError("无绑定")})

    plan = assemble_frame_export(
        ProjectScope(project_id=item.project_id, actor_id=UUID(int=999)),
        (item,),
        reader=reader,
        metadata_artifacts=_base_artifacts(),
        job=make_job(),
    )

    assert plan is None


def test_all_bound_items_generate_frames_scope_and_parquet() -> None:
    item = make_item(0, Split.TRAIN)
    plan = assemble_frame_export(
        ProjectScope(project_id=item.project_id, actor_id=UUID(int=999)),
        (item,),
        reader=Reader({item.episode_id: _result(item.episode_id)}),
        metadata_artifacts=_base_artifacts(),
        job=make_job(),
    )

    assert plan is not None
    paths = {artifact.path for artifact in plan.artifacts}
    assert "data/chunk-000/episode_000000.parquet" in paths
    info = next(item for item in plan.artifacts if item.path == "meta/info.json")
    sidecar = next(item for item in plan.artifacts if item.path == "ddp/sidecar.json")
    assert json.loads(info.data)["loadable_scope"] == "FRAMES"
    assert json.loads(sidecar.data)["loadable_scope"] == "FRAMES"
    assert plan.total_frames == 2


def test_partial_binding_fails_closed() -> None:
    first = make_item(0, Split.TRAIN)
    second = make_item(1, Split.TRAIN)
    reader = Reader(
        {first.episode_id: _result(first.episode_id)},
        {second.episode_id: FrameArtifactNoBindingError("无绑定")},
    )

    with pytest.raises(FrameExportAssemblyError, match="绑定不完整"):
        assemble_frame_export(
            ProjectScope(project_id=first.project_id, actor_id=UUID(int=999)),
            (first, second),
            reader=reader,
            metadata_artifacts=_base_artifacts(),
            job=make_job(),
        )


def test_inconsistent_explicit_fps_fails_closed() -> None:
    first = make_item(0, Split.TRAIN)
    second = make_item(1, Split.TRAIN)
    reader = Reader(
        {
            first.episode_id: _result(first.episode_id, fps=20.0),
            second.episode_id: _result(second.episode_id, fps=10.0),
        }
    )

    with pytest.raises(FrameExportAssemblyError, match="fps 不一致"):
        assemble_frame_export(
            ProjectScope(project_id=first.project_id, actor_id=UUID(int=999)),
            (first, second),
            reader=reader,
            metadata_artifacts=_base_artifacts(),
            job=make_job(),
        )


def test_empty_frames_fail_closed() -> None:
    item = make_item(0, Split.TRAIN)
    result = _result(item.episode_id)
    reader = Reader({item.episode_id: replace(result, frames=())})

    with pytest.raises(FrameExportAssemblyError, match="空帧"):
        assemble_frame_export(
            ProjectScope(project_id=item.project_id, actor_id=UUID(int=999)),
            (item,),
            reader=reader,
            metadata_artifacts=_base_artifacts(),
            job=make_job(),
        )
