"""STREAM provenance→Episode 绑定协调器测试。

使用真实 ``ProcessingArtifact``、``EpisodeBindingInput`` 和绑定服务，仓储仅
是内存 port 实现；不把 Mock 当数据库，也不读取 RawAsset 或对象内容。
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from app.application.processing.episode_binding import (
    EpisodeBindingWriteStatus,
    StreamEpisodeBindingService,
)
from app.application.processing.episode_binding_coordinator import (
    StreamEpisodeBindingCoordinator,
)
from app.domain.identity.models import ProjectScope
from app.domain.processing.artifacts import ProcessingArtifact, ProcessingArtifactKind
from app.domain.processing.enums import ProcessingStage
from app.domain.processing.episode_refs import ProcessingArtifactEpisodeRef
from app.domain.processing.errors import DomainValidationError

NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
MANIFEST_SHA = f"sha256:{'a' * 64}"


class InMemoryArtifactRepository:
    """按公开 port 语义过滤的产物目录。"""

    def __init__(self, artifacts: list[ProcessingArtifact] | None = None) -> None:
        self.artifacts = list(artifacts or [])
        self.list_calls: list[dict[str, object]] = []

    def list(
        self,
        scope: ProjectScope,
        *,
        run_id: UUID,
        stage: str | None = None,
        kind: str | None = None,
    ) -> list[ProcessingArtifact]:
        self.list_calls.append({"run_id": run_id, "stage": stage, "kind": kind})
        return [
            artifact
            for artifact in self.artifacts
            if artifact.project_id == scope.project_id
            and artifact.run_id == run_id
            and (stage is None or artifact.stage == stage)
            and (kind is None or artifact.kind == kind)
        ]


class InMemoryBindingRepository:
    """只实现绑定 port，并保留写入次数以验证幂等。"""

    def __init__(self) -> None:
        self.rows: list[ProcessingArtifactEpisodeRef] = []
        self.add_calls = 0

    def add_episode_ref(
        self,
        scope: ProjectScope,
        binding: ProcessingArtifactEpisodeRef,
    ) -> ProcessingArtifactEpisodeRef:
        scope.ensure(binding.project_id)
        self.add_calls += 1
        self.rows.append(binding)
        return binding

    def list_episode_refs_by_artifact(
        self,
        scope: ProjectScope,
        artifact_id: UUID,
    ) -> list[ProcessingArtifactEpisodeRef]:
        return [
            row
            for row in self.rows
            if row.project_id == scope.project_id and row.artifact_id == artifact_id
        ]


def _artifact(
    *,
    project_id: UUID,
    run_id: UUID,
    demo_index: int | None = None,
    kind: str = ProcessingArtifactKind.STREAM_EXTRACTION.value,
    stage: str = ProcessingStage.STREAM_EXTRACTION.value,
    object_key: str = "z/object.ndjson",
) -> ProcessingArtifact:
    provenance = {} if demo_index is None else {"demo_index": demo_index}
    return ProcessingArtifact(
        artifact_id=uuid4(),
        project_id=project_id,
        run_id=run_id,
        stage=stage,
        attempt=1,
        kind=kind,
        object_key=object_key,
        schema_version="ddp.processing.stream-extraction/1.0.0",
        content_type="application/x-ndjson",
        size_bytes=128,
        checksum_sha256="a" * 64,
        source_ref="raw/source.hdf5",
        created_at=NOW,
        created_by=uuid4(),
        provenance=provenance,
    )


def _coordinator(
    artifacts: list[ProcessingArtifact],
) -> tuple[StreamEpisodeBindingCoordinator, InMemoryBindingRepository]:
    artifact_repository = InMemoryArtifactRepository(artifacts)
    binding_repository = InMemoryBindingRepository()
    service = StreamEpisodeBindingService(binding_repository)
    return StreamEpisodeBindingCoordinator(artifact_repository, service), binding_repository


def _bind(
    coordinator: StreamEpisodeBindingCoordinator,
    scope: ProjectScope,
    *,
    run_id: UUID,
    demo_index: int = 3,
):
    return coordinator.bind(
        scope,
        run_id=run_id,
        demo_index=demo_index,
        episode_id=uuid4(),
        episode_version=1,
        manifest_sha256=MANIFEST_SHA,
        bound_by=scope.actor_id,
        binding_schema_version="ddp.processing-artifact-episode-ref/1.0.0",
        bound_at=NOW,
    )


def test_unique_provenance_match_creates_binding_from_real_artifact() -> None:
    project_id = uuid4()
    run_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    artifact = _artifact(project_id=project_id, run_id=run_id, demo_index=3)
    coordinator, bindings = _coordinator([artifact])

    result = _bind(coordinator, scope, run_id=run_id)

    assert result.results[0].status is EpisodeBindingWriteStatus.CREATED
    assert result.results[0].binding.artifact_id == artifact.artifact_id
    assert bindings.rows[0].project_id == project_id


def test_repeated_call_reuses_existing_binding_without_a_second_write() -> None:
    project_id = uuid4()
    run_id = uuid4()
    episode_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    artifact = _artifact(project_id=project_id, run_id=run_id, demo_index=3)
    coordinator, bindings = _coordinator([artifact])
    first = coordinator.bind(
        scope,
        run_id=run_id,
        demo_index=3,
        episode_id=episode_id,
        episode_version=1,
        manifest_sha256=MANIFEST_SHA,
        bound_by=scope.actor_id,
        binding_schema_version="ddp.processing-artifact-episode-ref/1.0.0",
        bound_at=NOW,
    )
    second = coordinator.bind(
        scope,
        run_id=run_id,
        demo_index=3,
        episode_id=episode_id,
        episode_version=1,
        manifest_sha256=MANIFEST_SHA,
        bound_by=scope.actor_id,
        binding_schema_version="ddp.processing-artifact-episode-ref/1.0.0",
        bound_at=NOW,
    )

    assert first.results[0].status is EpisodeBindingWriteStatus.CREATED
    assert second.results[0].status is EpisodeBindingWriteStatus.EXISTING
    assert bindings.add_calls == 1


def test_missing_provenance_is_blocked() -> None:
    project_id = uuid4()
    run_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    coordinator, bindings = _coordinator(
        [_artifact(project_id=project_id, run_id=run_id, demo_index=None)]
    )

    with pytest.raises(DomainValidationError, match="BLOCKED.*provenance"):
        _bind(coordinator, scope, run_id=run_id)

    assert bindings.rows == []


def test_multiple_provenance_candidates_are_a_conflict() -> None:
    project_id = uuid4()
    run_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    coordinator, bindings = _coordinator(
        [
            _artifact(project_id=project_id, run_id=run_id, demo_index=3),
            _artifact(
                project_id=project_id,
                run_id=run_id,
                demo_index=3,
                object_key="a/object.ndjson",
            ),
        ]
    )

    with pytest.raises(DomainValidationError, match="绑定冲突.*多个"):
        _bind(coordinator, scope, run_id=run_id)

    assert bindings.rows == []


def test_cross_project_artifact_is_not_visible_to_scope() -> None:
    owner_project_id = uuid4()
    other_project_id = uuid4()
    run_id = uuid4()
    scope = ProjectScope(project_id=other_project_id, actor_id=uuid4())
    coordinator, bindings = _coordinator(
        [_artifact(project_id=owner_project_id, run_id=run_id, demo_index=3)]
    )

    with pytest.raises(DomainValidationError, match="BLOCKED"):
        _bind(coordinator, scope, run_id=run_id)

    assert bindings.rows == []


def test_default_query_excludes_non_stream_kind() -> None:
    project_id = uuid4()
    run_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    coordinator, bindings = _coordinator(
        [
            _artifact(
                project_id=project_id,
                run_id=run_id,
                demo_index=3,
                kind=ProcessingArtifactKind.METADATA.value,
                stage=ProcessingStage.METADATA_EXTRACTION.value,
            )
        ]
    )

    with pytest.raises(DomainValidationError, match="BLOCKED"):
        _bind(coordinator, scope, run_id=run_id)

    assert bindings.rows == []


def test_old_artifact_with_empty_provenance_is_not_selected() -> None:
    project_id = uuid4()
    run_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    coordinator, bindings = _coordinator(
        [_artifact(project_id=project_id, run_id=run_id, demo_index=None)]
    )

    with pytest.raises(DomainValidationError, match="BLOCKED"):
        _bind(coordinator, scope, run_id=run_id)

    assert bindings.rows == []
