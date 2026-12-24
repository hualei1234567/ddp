"""ProcessingArtifact 到 Episode 绑定仓储测试：真实 SQLite，不 Mock 数据库。

覆盖新增绑定能力本身：写入与三类查询、项目作用域拒绝，以及
``(project_id, artifact_id, demo_index)`` 复合主键约束。
旧 ProcessingArtifact 的登记与查询回归由
``test_processing_artifacts_repository.py`` 独立覆盖，本文件不重复。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import app.infrastructure.db.models  # noqa: F401 - 注册全部 ORM 模型
import pytest
from app.domain.episodes.enums import EpisodeStatus
from app.domain.identity.errors import CrossProjectAccessError
from app.domain.identity.models import ProjectScope
from app.domain.processing.artifacts import ProcessingArtifact, ProcessingArtifactKind
from app.domain.processing.enums import ProcessingStage
from app.domain.processing.episode_refs import ProcessingArtifactEpisodeRef
from app.infrastructure.db.base import Base
from app.infrastructure.db.models.episodes import EpisodeModel
from app.infrastructure.db.models.processing import ProcessingRunModel
from app.infrastructure.db.session import create_db_engine, create_session_factory
from app.infrastructure.repositories.processing_artifacts import (
    SqlProcessingArtifactRepository,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, seed_identity

NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)


@pytest.fixture()
def factory() -> Iterator[sessionmaker[Session]]:
    engine = create_db_engine(
        "sqlite+pysqlite:///:memory:",
        pool_size=1,
        max_overflow=0,
        pool_timeout_seconds=5,
        connect_timeout_seconds=5,
    )
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    try:
        yield session_factory
    finally:
        engine.dispose()


def _run(session: Session, ids: ApiIds) -> UUID:
    run = ProcessingRunModel(
        id=uuid4(),
        project_id=ids.project_a,
        pipeline_version="pipeline-v1",
        input_refs=[f"raw/{ids.project_a}/asset"],
        created_by=ids.editor_a,
        updated_by=ids.editor_a,
    )
    session.add(run)
    session.flush()
    return run.id


def _artifact(*, ids: ApiIds, run_id: UUID, artifact_id: UUID) -> ProcessingArtifact:
    return ProcessingArtifact(
        artifact_id=artifact_id,
        project_id=ids.project_a,
        run_id=run_id,
        stage=ProcessingStage.METADATA_EXTRACTION.value,
        attempt=1,
        kind=ProcessingArtifactKind.METADATA.value,
        object_key=f"processing/{artifact_id}/metadata.json",
        schema_version="ddp.processing.metadata/1.0.0",
        content_type="application/json",
        size_bytes=128,
        checksum_sha256="a" * 64,
        source_ref=f"raw/{ids.project_a}/asset",
        created_at=NOW,
        created_by=ids.editor_a,
    )


def _episode(session: Session, *, ids: ApiIds, episode_id: UUID, code: str) -> None:
    session.add(
        EpisodeModel(
            id=episode_id,
            project_id=ids.project_a,
            episode_lineage_id=uuid4(),
            episode_version=1,
            code=code,
            device_ids=[],
            sensor_ids=[],
            status=EpisodeStatus.PENDING.value,
            scene_labels=[],
            start_time_ns=0,
            end_time_ns=1_000,
            duration_ns=1_000,
            time_domain="UTC",
            time_base={},
            canonical_schema_version="ddp.canonical/1.0.0",
            pipeline_id="fixture-pipeline",
            pipeline_version="pipeline-v1",
            segmentation_rule_version="segmentation-v1",
            calibration_snapshot=[],
            readiness_blockers=[],
            preview_refs=[],
            created_by=ids.editor_a,
            updated_by=ids.editor_a,
        )
    )
    session.flush()


def _binding(
    *,
    ids: ApiIds,
    artifact_id: UUID,
    episode_id: UUID,
    demo_index: int,
) -> ProcessingArtifactEpisodeRef:
    return ProcessingArtifactEpisodeRef(
        project_id=ids.project_a,
        artifact_id=artifact_id,
        episode_id=episode_id,
        episode_version=1,
        demo_index=demo_index,
        episode_manifest_sha256="sha256:" + "b" * 64,
        binding_schema_version="ddp.processing.artifact-episode-ref/1.0.0",
        bound_at=NOW,
        bound_by=ids.editor_a,
    )


def test_binding_write_and_query_by_artifact_episode_and_project(
    factory: sessionmaker[Session],
) -> None:
    ids = seed_identity(factory)
    scope = ProjectScope(project_id=ids.project_a, actor_id=ids.editor_a)
    artifact_a = uuid4()
    artifact_b = uuid4()
    episode_a = uuid4()
    episode_b = uuid4()

    with factory() as session:
        run_id = _run(session, ids)
        repo = SqlProcessingArtifactRepository(session)
        repo.add(scope, _artifact(ids=ids, run_id=run_id, artifact_id=artifact_a))
        repo.add(scope, _artifact(ids=ids, run_id=run_id, artifact_id=artifact_b))
        _episode(session, ids=ids, episode_id=episode_a, code="episode-a")
        _episode(session, ids=ids, episode_id=episode_b, code="episode-b")

        first = _binding(
            ids=ids,
            artifact_id=artifact_a,
            episode_id=episode_a,
            demo_index=0,
        )
        second = _binding(
            ids=ids,
            artifact_id=artifact_a,
            episode_id=episode_b,
            demo_index=1,
        )
        third = _binding(
            ids=ids,
            artifact_id=artifact_b,
            episode_id=episode_a,
            demo_index=0,
        )
        for binding in (first, second, third):
            assert repo.add_episode_ref(scope, binding) == binding
        session.commit()

        by_artifact = repo.list_episode_refs_by_artifact(scope, artifact_a)
        by_episode = repo.list_episode_refs_by_episode(scope, episode_a)
        by_project = repo.list_episode_refs(scope)

    assert by_artifact == [first, second]
    assert {item.artifact_id for item in by_episode} == {artifact_a, artifact_b}
    assert {item.episode_id for item in by_episode} == {episode_a}
    assert by_project == sorted(
        (first, second, third),
        key=lambda item: (item.artifact_id, item.demo_index),
    )
    assert all(item.bound_at.tzinfo is not None for item in by_project)


def test_binding_write_and_read_are_project_scoped(
    factory: sessionmaker[Session],
) -> None:
    ids = seed_identity(factory)
    owner_scope = ProjectScope(project_id=ids.project_a, actor_id=ids.editor_a)
    other_scope = ProjectScope(project_id=ids.project_b, actor_id=ids.outsider)
    artifact_id = uuid4()
    episode_id = uuid4()

    with factory() as session:
        run_id = _run(session, ids)
        repo = SqlProcessingArtifactRepository(session)
        repo.add(owner_scope, _artifact(ids=ids, run_id=run_id, artifact_id=artifact_id))
        _episode(session, ids=ids, episode_id=episode_id, code="episode-scope")
        binding = _binding(
            ids=ids,
            artifact_id=artifact_id,
            episode_id=episode_id,
            demo_index=0,
        )
        with pytest.raises(CrossProjectAccessError):
            repo.add_episode_ref(other_scope, binding)

        assert repo.list_episode_refs(other_scope) == []
        assert repo.list_episode_refs_by_artifact(other_scope, artifact_id) == []
        assert repo.list_episode_refs_by_episode(other_scope, episode_id) == []


def test_same_artifact_and_demo_index_is_rejected_by_composite_primary_key(
    factory: sessionmaker[Session],
) -> None:
    ids = seed_identity(factory)
    scope = ProjectScope(project_id=ids.project_a, actor_id=ids.editor_a)
    artifact_id = uuid4()
    episode_a = uuid4()
    episode_b = uuid4()

    with factory() as session:
        run_id = _run(session, ids)
        repo = SqlProcessingArtifactRepository(session)
        repo.add(scope, _artifact(ids=ids, run_id=run_id, artifact_id=artifact_id))
        _episode(session, ids=ids, episode_id=episode_a, code="episode-unique-a")
        _episode(session, ids=ids, episode_id=episode_b, code="episode-unique-b")
        repo.add_episode_ref(
            scope,
            _binding(
                ids=ids,
                artifact_id=artifact_id,
                episode_id=episode_a,
                demo_index=0,
            ),
        )
        session.commit()

        with pytest.raises(IntegrityError):
            repo.add_episode_ref(
                scope,
                _binding(
                    ids=ids,
                    artifact_id=artifact_id,
                    episode_id=episode_b,
                    demo_index=0,
                ),
            )
        session.rollback()
