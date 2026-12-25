"""ProcessingArtifact→Episode 绑定 Application 用例测试。

使用内存端口替身承载存储行为，绑定对象仍由真实
``ProcessingArtifactEpisodeRef`` 领域实体校验；不连接数据库，也不把 Mock
当作数据库。
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from app.application.processing.episode_binding import (
    EpisodeBindingInput,
    EpisodeBindingWriteStatus,
    StreamEpisodeBindingService,
)
from app.domain.identity.errors import CrossProjectAccessError
from app.domain.identity.models import ProjectScope
from app.domain.processing.episode_refs import ProcessingArtifactEpisodeRef
from app.domain.processing.errors import DomainValidationError

NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
MANIFEST_SHA = f"sha256:{'a' * 64}"


class InMemoryBindingRepository:
    """只实现绑定端口，保留写入次数以验证幂等行为。"""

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


def _input(
    *,
    project_id: UUID,
    artifact_id: UUID | None = None,
    episode_id: UUID | None = None,
    demo_index: int = 0,
    episode_version: int = 1,
    bound_by: UUID | None = None,
    episode_manifest_sha256: str = MANIFEST_SHA,
) -> EpisodeBindingInput:
    return EpisodeBindingInput(
        project_id=project_id,
        artifact_id=artifact_id or uuid4(),
        episode_id=episode_id or uuid4(),
        episode_version=episode_version,
        demo_index=demo_index,
        episode_manifest_sha256=episode_manifest_sha256,
        binding_schema_version="ddp.processing-artifact-episode-ref/1.0.0",
        bound_at=NOW,
        bound_by=bound_by or uuid4(),
    )


def _service() -> tuple[StreamEpisodeBindingService, InMemoryBindingRepository]:
    repository = InMemoryBindingRepository()
    return StreamEpisodeBindingService(repository), repository


def test_bind_batch_uses_explicit_mapping_and_returns_auditable_created_results() -> None:
    project_id = uuid4()
    actor_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=actor_id)
    artifact_id = uuid4()
    episode_id = uuid4()
    service, repository = _service()

    result = service.bind_batch(
        scope,
        [
            _input(
                project_id=project_id,
                artifact_id=artifact_id,
                episode_id=episode_id,
                demo_index=3,
                bound_by=actor_id,
            )
        ],
    )

    assert result.created_count == 1
    assert result.existing_count == 0
    assert result.results[0].status is EpisodeBindingWriteStatus.CREATED
    assert result.results[0].binding.artifact_id == artifact_id
    assert result.results[0].binding.episode_id == episode_id
    assert result.results[0].binding.demo_index == 3
    assert result.results[0].binding.bound_by == actor_id
    assert repository.rows == [result.results[0].binding]


def test_same_existing_binding_is_idempotent_without_a_second_write() -> None:
    project_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    item = _input(project_id=project_id)
    service, repository = _service()

    first = service.bind(scope, [item])
    second = service.bind(scope, [item])

    assert first.results[0].status is EpisodeBindingWriteStatus.CREATED
    assert second.results[0].status is EpisodeBindingWriteStatus.EXISTING
    assert second.results[0].binding == first.results[0].binding
    assert repository.add_calls == 1
    assert len(repository.rows) == 1


def test_same_artifact_and_demo_index_cannot_point_to_another_episode() -> None:
    project_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    artifact_id = uuid4()
    service, repository = _service()
    first = _input(project_id=project_id, artifact_id=artifact_id, episode_id=uuid4())
    service.bind(scope, [first])
    conflicting = _input(
        project_id=project_id,
        artifact_id=artifact_id,
        episode_id=uuid4(),
    )

    with pytest.raises(DomainValidationError, match="不同 Episode"):
        service.bind(scope, [conflicting])

    assert repository.add_calls == 1
    assert len(repository.rows) == 1


def test_cross_project_batch_is_rejected_before_any_write() -> None:
    project_id = uuid4()
    other_project_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    service, repository = _service()

    with pytest.raises(CrossProjectAccessError):
        service.bind(
            scope,
            [
                _input(project_id=project_id),
                _input(project_id=other_project_id),
            ],
        )

    assert repository.add_calls == 0
    assert repository.rows == []


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ([], "绑定批次不能为空"),
        (
            "duplicate-same-binding",
            "重复的同一绑定",
        ),
        (
            "duplicate-key",
            r"重复的 artifact_id\+demo_index",
        ),
    ],
)
def test_invalid_batch_shape_and_duplicates_are_rejected(
    inputs: list[EpisodeBindingInput] | str,
    message: str,
) -> None:
    project_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    service, repository = _service()
    if inputs == "duplicate-same-binding":
        item = _input(project_id=project_id)
        batch = [item, item]
    elif inputs == "duplicate-key":
        artifact_id = uuid4()
        batch = [
            _input(project_id=project_id, artifact_id=artifact_id, episode_id=uuid4()),
            _input(project_id=project_id, artifact_id=artifact_id, episode_id=uuid4()),
        ]
    else:
        batch = inputs

    with pytest.raises(DomainValidationError, match=message):
        service.bind(scope, batch)

    assert repository.add_calls == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("episode_version", 0),
        ("episode_version", -1),
        ("demo_index", -1),
        ("episode_manifest_sha256", "not-a-sha256"),
    ],
)
def test_input_dto_rejects_invalid_version_index_or_hash(field: str, value: object) -> None:
    with pytest.raises(DomainValidationError):
        _input(project_id=uuid4(), **{field: value})


def test_batch_preserves_input_order_for_mixed_created_and_existing_results() -> None:
    project_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    first = _input(project_id=project_id, demo_index=0)
    second = _input(project_id=project_id, demo_index=1)
    service, repository = _service()
    service.bind(scope, [first, second])

    result = service.bind(scope, [second, first])

    assert [item.binding.demo_index for item in result.results] == [1, 0]
    assert all(item.status is EpisodeBindingWriteStatus.EXISTING for item in result.results)
    assert repository.add_calls == 2


def test_bound_metadata_change_is_not_treated_as_idempotent_overwrite() -> None:
    project_id = uuid4()
    scope = ProjectScope(project_id=project_id, actor_id=uuid4())
    artifact_id = uuid4()
    episode_id = uuid4()
    service, repository = _service()
    service.bind(
        scope,
        [_input(project_id=project_id, artifact_id=artifact_id, episode_id=episode_id)],
    )
    changed_version = _input(
        project_id=project_id,
        artifact_id=artifact_id,
        episode_id=episode_id,
        episode_version=2,
    )

    with pytest.raises(DomainValidationError, match="版本或审计字段不同"):
        service.bind(scope, [changed_version])

    assert repository.add_calls == 1
