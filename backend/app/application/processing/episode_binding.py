"""ProcessingArtifact→Episode 显式绑定用例。

这里的绑定是一个独立的 Application 能力：调用方必须提交完整的
``demo_index → Episode 版本`` 映射，服务不会读取 RawAsset、source_ref 或对象
路径来猜测归属。真实的持久化由 ``ProcessingArtifactBindingRepository`` 端口
完成，下一波接线可以复用本服务而不改变现有 Processing Pipeline。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from app.application.processing.ports import ProcessingArtifactBindingRepository
from app.domain.identity.models import ProjectScope
from app.domain.processing.episode_refs import (
    BINDING_SCHEMA_VERSION_MAX_LENGTH,
    ProcessingArtifactEpisodeRef,
)
from app.domain.processing.errors import DomainValidationError
from app.domain.processing.validation import (
    aware_datetime,
    non_negative_int,
    positive_int,
    required_text,
    required_uuid,
    validate_sha256,
)


@dataclass(frozen=True, slots=True)
class EpisodeBindingInput:
    """一条绑定命令的完整显式输入。

    ``project_id`` 仅用于表达调用方提交的映射，权威项目边界仍来自
    :class:`ProjectScope`；服务会在任何仓储读写前校验二者一致。
    """

    project_id: UUID
    artifact_id: UUID
    episode_id: UUID
    episode_version: int
    demo_index: int
    episode_manifest_sha256: str
    binding_schema_version: str
    bound_at: datetime
    bound_by: UUID

    def __post_init__(self) -> None:
        for field_name in ("project_id", "artifact_id", "episode_id", "bound_by"):
            object.__setattr__(
                self,
                field_name,
                required_uuid(getattr(self, field_name), field_name),
            )
        object.__setattr__(
            self,
            "episode_version",
            positive_int(self.episode_version, "episode_version"),
        )
        object.__setattr__(self, "demo_index", non_negative_int(self.demo_index, "demo_index"))
        object.__setattr__(
            self,
            "episode_manifest_sha256",
            validate_sha256(self.episode_manifest_sha256, "episode_manifest_sha256"),
        )
        object.__setattr__(
            self,
            "binding_schema_version",
            required_text(
                self.binding_schema_version,
                "binding_schema_version",
                max_length=BINDING_SCHEMA_VERSION_MAX_LENGTH,
            ),
        )
        bound_at = aware_datetime(self.bound_at, "bound_at")
        object.__setattr__(self, "bound_at", bound_at.astimezone(UTC))

    def to_domain(self) -> ProcessingArtifactEpisodeRef:
        """转换为领域实体，保持 DTO 与持久化对象的边界清晰。"""
        return ProcessingArtifactEpisodeRef(
            project_id=self.project_id,
            artifact_id=self.artifact_id,
            episode_id=self.episode_id,
            episode_version=self.episode_version,
            demo_index=self.demo_index,
            episode_manifest_sha256=self.episode_manifest_sha256,
            binding_schema_version=self.binding_schema_version,
            bound_at=self.bound_at,
            bound_by=self.bound_by,
        )


class EpisodeBindingWriteStatus(StrEnum):
    """单条绑定的可审计写入结果。"""

    CREATED = "created"
    EXISTING = "existing"


@dataclass(frozen=True, slots=True)
class EpisodeBindingResult:
    """单条绑定的结果与完整领域记录。"""

    binding: ProcessingArtifactEpisodeRef
    status: EpisodeBindingWriteStatus


@dataclass(frozen=True, slots=True)
class EpisodeBindingBatchResult:
    """批量绑定结果；顺序与输入顺序一致，便于调用方审计对账。"""

    results: tuple[EpisodeBindingResult, ...]

    @property
    def created_count(self) -> int:
        return sum(item.status is EpisodeBindingWriteStatus.CREATED for item in self.results)

    @property
    def existing_count(self) -> int:
        return sum(item.status is EpisodeBindingWriteStatus.EXISTING for item in self.results)


class StreamEpisodeBindingService:
    """只处理显式映射的 ProcessingArtifact→Episode Application 用例。"""

    def __init__(self, bindings: ProcessingArtifactBindingRepository) -> None:
        self._bindings = bindings

    def bind_batch(
        self,
        scope: ProjectScope,
        inputs: Sequence[EpisodeBindingInput],
    ) -> EpisodeBindingBatchResult:
        """校验并写入一批绑定，已存在的完全相同绑定按幂等成功返回。

        所有批量规则在第一次 ``add_episode_ref`` 前完成，避免批次后半段失败
        留下前半段的部分写入。并发调用仍由仓储/数据库的唯一约束兜底。
        """
        items = tuple(inputs)
        if not items:
            raise DomainValidationError("绑定批次不能为空")

        candidates = self._validate_batch(scope, items)
        existing = self._load_existing(scope, candidates)
        results: list[EpisodeBindingResult] = []
        to_create: list[ProcessingArtifactEpisodeRef] = []

        for candidate in candidates:
            current = existing.get((candidate.artifact_id, candidate.demo_index))
            if current is None:
                to_create.append(candidate)
                continue
            if current != candidate:
                self._raise_existing_conflict(current, candidate)
            results.append(
                EpisodeBindingResult(
                    binding=current,
                    status=EpisodeBindingWriteStatus.EXISTING,
                )
            )

        created_by_key: dict[tuple[UUID, int], EpisodeBindingResult] = {}
        for candidate in to_create:
            written = self._bindings.add_episode_ref(scope, candidate)
            scope.ensure(written.project_id)
            result = EpisodeBindingResult(
                binding=written,
                status=EpisodeBindingWriteStatus.CREATED,
            )
            created_by_key[(candidate.artifact_id, candidate.demo_index)] = result

        for candidate in candidates:
            key = (candidate.artifact_id, candidate.demo_index)
            if key in created_by_key:
                results.append(created_by_key[key])

        result_by_key = {
            (item.binding.artifact_id, item.binding.demo_index): item for item in results
        }
        return EpisodeBindingBatchResult(
            results=tuple(
                result_by_key[(candidate.artifact_id, candidate.demo_index)]
                for candidate in candidates
            )
        )

    def bind(
        self,
        scope: ProjectScope,
        inputs: Sequence[EpisodeBindingInput],
    ) -> EpisodeBindingBatchResult:
        """``bind_batch`` 的简洁调用入口。"""
        return self.bind_batch(scope, inputs)

    @staticmethod
    def _validate_batch(
        scope: ProjectScope,
        inputs: tuple[EpisodeBindingInput, ...],
    ) -> tuple[ProcessingArtifactEpisodeRef, ...]:
        seen: dict[tuple[UUID, int], EpisodeBindingInput] = {}
        candidates: list[ProcessingArtifactEpisodeRef] = []
        for item in inputs:
            if not isinstance(item, EpisodeBindingInput):
                raise DomainValidationError("绑定批次只能包含 EpisodeBindingInput")
            scope.ensure(item.project_id)
            key = (item.artifact_id, item.demo_index)
            previous = seen.get(key)
            if previous is not None:
                if previous == item:
                    raise DomainValidationError("绑定批次包含重复的同一绑定")
                raise DomainValidationError("绑定批次包含重复的 artifact_id+demo_index")
            seen[key] = item
            candidates.append(item.to_domain())
        return tuple(candidates)

    def _load_existing(
        self,
        scope: ProjectScope,
        candidates: tuple[ProcessingArtifactEpisodeRef, ...],
    ) -> dict[tuple[UUID, int], ProcessingArtifactEpisodeRef]:
        existing: dict[tuple[UUID, int], ProcessingArtifactEpisodeRef] = {}
        artifact_ids = {item.artifact_id for item in candidates}
        for artifact_id in artifact_ids:
            for current in self._bindings.list_episode_refs_by_artifact(scope, artifact_id):
                scope.ensure(current.project_id)
                key = (current.artifact_id, current.demo_index)
                if key in existing and existing[key] != current:
                    raise DomainValidationError("仓储返回了冲突的 artifact_id+demo_index 绑定")
                existing[key] = current
        return existing

    @staticmethod
    def _raise_existing_conflict(
        current: ProcessingArtifactEpisodeRef,
        candidate: ProcessingArtifactEpisodeRef,
    ) -> None:
        if current.episode_id != candidate.episode_id:
            raise DomainValidationError("artifact_id+demo_index 已绑定到不同 Episode，禁止重新指向")
        raise DomainValidationError(
            "artifact_id+demo_index 已存在但绑定版本或审计字段不同，禁止覆盖"
        )


__all__ = [
    "EpisodeBindingBatchResult",
    "EpisodeBindingInput",
    "EpisodeBindingResult",
    "EpisodeBindingWriteStatus",
    "StreamEpisodeBindingService",
]
