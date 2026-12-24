"""逐帧 ProcessingArtifact 只读适配器测试。

测试 double 只实现应用端口：对象内容仍通过真实的
``parse_stream_extraction_ndjson`` 解析，不把 mock 返回值当作验收结果。
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from app.application.datasets.frame_artifact_reader import (
    FrameArtifactAmbiguousBindingError,
    FrameArtifactHashMismatchError,
    FrameArtifactMetadataError,
    FrameArtifactNoBindingError,
    FrameArtifactObjectMissingError,
    FrameArtifactParserError,
    FrameArtifactProjectMismatchError,
    FrameArtifactReaderService,
    FrameArtifactSizeMismatchError,
    FrameArtifactTemporalProvenanceError,
    TemporalProvenanceStatus,
)
from app.application.processing.ports import ObjectMissingError
from app.domain.identity.models import ProjectScope
from app.domain.processing.artifacts import ProcessingArtifact, ProcessingArtifactKind
from app.domain.processing.enums import ProcessingStage
from app.domain.processing.episode_refs import ProcessingArtifactEpisodeRef

NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)


class InMemoryBindings:
    def __init__(self, refs: list[ProcessingArtifactEpisodeRef] | None = None) -> None:
        self.refs = list(refs or [])

    def list_episode_refs_by_episode(
        self,
        scope: ProjectScope,
        episode_id: UUID,
    ) -> list[ProcessingArtifactEpisodeRef]:
        # 故意不替服务过滤，验证应用层对返回值再次 fail-closed。
        return [ref for ref in self.refs if ref.episode_id == episode_id]


class InMemoryArtifacts:
    def __init__(self, artifacts: list[ProcessingArtifact]) -> None:
        self.artifacts = {item.artifact_id: item for item in artifacts}

    def get(self, scope: ProjectScope, artifact_id: UUID) -> ProcessingArtifact | None:
        return self.artifacts.get(artifact_id)


class InMemoryStageArtifactStore:
    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = dict(objects)
        self.read_calls: list[tuple[str, int]] = []

    def read_bytes(self, object_key: str, *, max_bytes: int) -> bytes:
        self.read_calls.append((object_key, max_bytes))
        if object_key not in self.objects:
            raise ObjectMissingError("对象不存在")
        data = self.objects[object_key]
        if len(data) > max_bytes:
            raise AssertionError("测试对象存储没有遵守有界读取")
        return data


def _stream_ndjson(*, with_action: bool = True, with_timestamps: bool = True) -> bytes:
    lines: list[dict[str, object]] = [
        {
            "_meta": {
                "schema_version": "ddp.processing.stream-extraction/1.0.0",
                "action_source": "PRESENT" if with_action else "ACTION_SOURCE_ABSENT",
            }
        }
    ]
    for index in range(2):
        timestamp = 1_000_000_000 + index * 50_000_000 if with_timestamps else None
        lines.append(
            {
                "type": "observation",
                "frame_index": index,
                "values": [float(index), 1.0],
                "timestamp_ns": timestamp,
            }
        )
        if with_action:
            lines.append(
                {
                    "type": "action",
                    "frame_index": index,
                    "values": [float(index + 10)],
                    "timestamp_ns": timestamp,
                }
            )
    return b"".join((json.dumps(line, sort_keys=True) + "\n").encode("utf-8") for line in lines)


def _binding(
    *,
    project_id: UUID,
    episode_id: UUID,
    artifact_id: UUID,
    demo_index: int = 3,
) -> ProcessingArtifactEpisodeRef:
    return ProcessingArtifactEpisodeRef(
        project_id=project_id,
        artifact_id=artifact_id,
        episode_id=episode_id,
        episode_version=1,
        demo_index=demo_index,
        episode_manifest_sha256=f"sha256:{'b' * 64}",
        binding_schema_version="ddp.processing-artifact-episode-ref/1.0.0",
        bound_at=NOW,
        bound_by=uuid4(),
    )


def _artifact(
    *,
    project_id: UUID,
    data: bytes,
    artifact_id: UUID,
    kind: str = ProcessingArtifactKind.STREAM_EXTRACTION.value,
    stage: str = ProcessingStage.STREAM_EXTRACTION.value,
    checksum: str | None = None,
    size_bytes: int | None = None,
    provenance: dict[str, object] | None = None,
) -> ProcessingArtifact:
    return ProcessingArtifact(
        artifact_id=artifact_id,
        project_id=project_id,
        run_id=uuid4(),
        stage=stage,
        attempt=1,
        kind=kind,
        object_key=f"processing-run/{artifact_id}.ndjson",
        schema_version="ddp.processing.stream-extraction/1.0.0",
        content_type="application/x-ndjson",
        size_bytes=len(data) if size_bytes is None else size_bytes,
        checksum_sha256=hashlib.sha256(data).hexdigest() if checksum is None else checksum,
        source_ref="raw/source.hdf5",
        created_at=NOW,
        created_by=uuid4(),
        provenance=provenance if provenance is not None else {"demo_index": 3, "fps": 20.0},
    )


def _service(
    *,
    project_id: UUID,
    episode_id: UUID,
    data: bytes | None = None,
    artifact: ProcessingArtifact | None = None,
    refs: list[ProcessingArtifactEpisodeRef] | None = None,
) -> tuple[FrameArtifactReaderService, ProjectScope, InMemoryStageArtifactStore]:
    payload = data or _stream_ndjson()
    artifact_id = artifact.artifact_id if artifact is not None else uuid4()
    current_artifact = artifact or _artifact(
        project_id=project_id,
        data=payload,
        artifact_id=artifact_id,
    )
    store = InMemoryStageArtifactStore({current_artifact.object_key: payload})
    binding = _binding(
        project_id=project_id,
        episode_id=episode_id,
        artifact_id=artifact_id,
    )
    service = FrameArtifactReaderService(
        InMemoryBindings(refs if refs is not None else [binding]),
        InMemoryArtifacts([current_artifact]),
        store,
    )
    return service, ProjectScope(project_id=project_id, actor_id=uuid4()), store


def test_happy_path_reads_unique_bound_artifact_and_verifies_content() -> None:
    project_id, episode_id = uuid4(), uuid4()
    service, scope, store = _service(project_id=project_id, episode_id=episode_id)

    result = service.read(scope, episode_id)

    assert result.episode_id == episode_id
    assert result.artifact_id
    assert result.demo_index == 3
    assert result.source_object_key.endswith(".ndjson")
    assert len(result.source_sha256) == 64
    assert len(result.frames) == 2
    assert result.fps == 20.0
    assert result.fps_provenance is TemporalProvenanceStatus.VERIFIED_EXPLICIT
    assert result.timestamp_provenance is TemporalProvenanceStatus.VERIFIED_SOURCE_TIMESTAMP
    assert store.read_calls[0][1] == len(_stream_ndjson())


def test_timestamp_is_usable_without_guessing_fps() -> None:
    project_id, episode_id = uuid4(), uuid4()
    payload = _stream_ndjson()
    artifact_id = uuid4()
    artifact = _artifact(
        project_id=project_id,
        data=payload,
        artifact_id=artifact_id,
        provenance={"demo_index": 3},
    )
    service, scope, _ = _service(
        project_id=project_id,
        episode_id=episode_id,
        data=payload,
        artifact=artifact,
    )

    result = service.read(scope, episode_id)

    assert result.fps is None
    assert result.fps_provenance is TemporalProvenanceStatus.UNVERIFIED
    assert result.timestamp_provenance is TemporalProvenanceStatus.VERIFIED_SOURCE_TIMESTAMP


def test_no_binding_fails_closed() -> None:
    service, scope, _ = _service(project_id=uuid4(), episode_id=uuid4(), refs=[])

    with pytest.raises(FrameArtifactNoBindingError, match="没有显式 artifact 绑定"):
        service.read(scope, uuid4())


def test_multiple_bindings_fail_closed() -> None:
    project_id, episode_id = uuid4(), uuid4()
    first = _binding(project_id=project_id, episode_id=episode_id, artifact_id=uuid4())
    second = _binding(project_id=project_id, episode_id=episode_id, artifact_id=uuid4())
    service, scope, _ = _service(
        project_id=project_id,
        episode_id=episode_id,
        refs=[first, second],
    )

    with pytest.raises(FrameArtifactAmbiguousBindingError, match="要求唯一"):
        service.read(scope, episode_id)


def test_cross_project_binding_fails_closed() -> None:
    project_id, episode_id = uuid4(), uuid4()
    foreign = _binding(project_id=uuid4(), episode_id=episode_id, artifact_id=uuid4())
    service, scope, _ = _service(
        project_id=project_id,
        episode_id=episode_id,
        refs=[foreign],
    )

    with pytest.raises(FrameArtifactProjectMismatchError):
        service.read(scope, episode_id)


@pytest.mark.parametrize(
    ("kind", "stage"),
    [
        (ProcessingArtifactKind.METADATA.value, ProcessingStage.METADATA_EXTRACTION.value),
        (ProcessingArtifactKind.STREAM_EXTRACTION.value, ProcessingStage.METADATA_EXTRACTION.value),
    ],
)
def test_kind_or_stage_mismatch_is_rejected(kind: str, stage: str) -> None:
    project_id, episode_id = uuid4(), uuid4()
    data = _stream_ndjson()
    artifact = _artifact(
        project_id=project_id,
        data=data,
        artifact_id=uuid4(),
        kind=kind,
        stage=stage,
    )
    service, scope, store = _service(
        project_id=project_id,
        episode_id=episode_id,
        data=data,
        artifact=artifact,
    )

    with pytest.raises(FrameArtifactMetadataError, match="不符"):
        service.read(scope, episode_id)
    assert store.read_calls == []


def test_size_mismatch_is_explicit() -> None:
    project_id, episode_id = uuid4(), uuid4()
    data = _stream_ndjson()
    artifact = _artifact(
        project_id=project_id,
        data=data,
        artifact_id=uuid4(),
        size_bytes=len(data) + 1,
    )
    service, scope, _ = _service(
        project_id=project_id,
        episode_id=episode_id,
        data=data,
        artifact=artifact,
    )

    with pytest.raises(FrameArtifactSizeMismatchError, match="size_bytes"):
        service.read(scope, episode_id)


def test_hash_mismatch_is_explicit() -> None:
    project_id, episode_id = uuid4(), uuid4()
    data = _stream_ndjson()
    artifact = _artifact(
        project_id=project_id,
        data=data,
        artifact_id=uuid4(),
        checksum="a" * 64,
    )
    service, scope, _ = _service(
        project_id=project_id,
        episode_id=episode_id,
        data=data,
        artifact=artifact,
    )

    with pytest.raises(FrameArtifactHashMismatchError, match="checksum_sha256"):
        service.read(scope, episode_id)


def test_missing_object_is_explicit() -> None:
    project_id, episode_id = uuid4(), uuid4()
    data = _stream_ndjson()
    artifact = _artifact(project_id=project_id, data=data, artifact_id=uuid4())
    service, scope, store = _service(
        project_id=project_id,
        episode_id=episode_id,
        data=b"",
        artifact=artifact,
    )
    store.objects.clear()

    with pytest.raises(FrameArtifactObjectMissingError, match="对象不存在"):
        service.read(scope, episode_id)


def test_parser_failure_for_historical_no_action_is_explicit() -> None:
    project_id, episode_id = uuid4(), uuid4()
    data = _stream_ndjson(with_action=False)
    artifact = _artifact(project_id=project_id, data=data, artifact_id=uuid4())
    service, scope, _ = _service(
        project_id=project_id,
        episode_id=episode_id,
        data=data,
        artifact=artifact,
    )

    with pytest.raises(FrameArtifactParserError, match="action"):
        service.read(scope, episode_id)


def test_parser_failure_is_explicit_and_never_returns_empty_success() -> None:
    project_id, episode_id = uuid4(), uuid4()
    data = b'{"_meta":{"action_source":"PRESENT"}}\n'
    artifact = _artifact(project_id=project_id, data=data, artifact_id=uuid4())
    service, scope, _ = _service(
        project_id=project_id,
        episode_id=episode_id,
        data=data,
        artifact=artifact,
    )

    with pytest.raises(FrameArtifactParserError):
        service.read(scope, episode_id)


def test_missing_temporal_evidence_is_not_downgraded_to_nominal_fps() -> None:
    project_id, episode_id = uuid4(), uuid4()
    data = _stream_ndjson(with_timestamps=False)
    artifact = _artifact(
        project_id=project_id,
        data=data,
        artifact_id=uuid4(),
        provenance={"demo_index": 3},
    )
    service, scope, _ = _service(
        project_id=project_id,
        episode_id=episode_id,
        data=data,
        artifact=artifact,
    )

    with pytest.raises(FrameArtifactTemporalProvenanceError, match="fps"):
        service.read(scope, episode_id)


def test_metadata_only_artifact_is_unchanged_and_not_read_as_frames() -> None:
    project_id, episode_id = uuid4(), uuid4()
    data = _stream_ndjson()
    artifact = _artifact(
        project_id=project_id,
        data=data,
        artifact_id=uuid4(),
        kind=ProcessingArtifactKind.METADATA.value,
        stage=ProcessingStage.METADATA_EXTRACTION.value,
    )
    service, scope, store = _service(
        project_id=project_id,
        episode_id=episode_id,
        data=data,
        artifact=artifact,
    )

    with pytest.raises(FrameArtifactMetadataError, match="kind"):
        service.read(scope, episode_id)
    assert store.read_calls == []
