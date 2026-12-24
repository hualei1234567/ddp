"""按已登记 provenance 选择 STREAM 产物并发起 Episode 绑定。

协调器只负责两件事：在项目作用域内查询产物目录，以及把唯一命中的产物
转换成已有的 :class:`EpisodeBindingInput`。Episode 归属不从 ``object_key``、
``source_ref`` 或查询结果顺序推断；真正的幂等与冲突规则继续由
``StreamEpisodeBindingService`` 负责。
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from app.application.processing.episode_binding import (
    EpisodeBindingBatchResult,
    EpisodeBindingInput,
    StreamEpisodeBindingService,
)
from app.application.processing.ports import ProcessingArtifactRepository
from app.domain.identity.models import ProjectScope
from app.domain.processing.artifacts import ProcessingArtifactKind
from app.domain.processing.enums import ProcessingStage
from app.domain.processing.errors import DomainValidationError
from app.domain.processing.validation import non_negative_int, required_uuid


class StreamEpisodeBindingCoordinator:
    """从 provenance 精确选择一个产物，再复用显式绑定服务。"""

    def __init__(
        self,
        artifacts: ProcessingArtifactRepository,
        binding_service: StreamEpisodeBindingService,
    ) -> None:
        self._artifacts = artifacts
        self._binding_service = binding_service

    def bind(
        self,
        scope: ProjectScope,
        *,
        run_id: UUID,
        demo_index: int,
        episode_id: UUID,
        episode_version: int,
        manifest_sha256: str,
        bound_by: UUID,
        binding_schema_version: str,
        bound_at: datetime,
        stage: str | None = None,
        kind: str | None = None,
    ) -> EpisodeBindingBatchResult:
        """绑定一个 demo；没有唯一 provenance 命中时 fail closed。

        ``project_id`` 从服务端 ``scope`` 派生，调用方不能通过绑定输入改变
        项目边界。``stage`` 和 ``kind`` 仅用于收窄产物目录查询，默认分别为
        ``STREAM_EXTRACTION`` 阶段和类型。
        """
        run_id = required_uuid(run_id, "run_id")
        demo_index = non_negative_int(demo_index, "demo_index")
        resolved_stage = ProcessingStage.STREAM_EXTRACTION.value if stage is None else stage
        resolved_kind = ProcessingArtifactKind.STREAM_EXTRACTION.value if kind is None else kind

        artifacts = self._artifacts.list(
            scope,
            run_id=run_id,
            stage=resolved_stage,
            kind=resolved_kind,
        )
        for artifact in artifacts:
            # Repository 端口要求按 scope 过滤；应用层再守一层，避免错误适配器
            # 把别的项目记录带入绑定流程。
            scope.ensure(artifact.project_id)

        matches = [
            artifact
            for artifact in artifacts
            if artifact.provenance.get("demo_index") == demo_index
        ]
        if not matches:
            raise DomainValidationError(
                "BLOCKED：未找到与 "
                f"run_id={run_id}、demo_index={demo_index} 严格匹配的 "
                f"{resolved_kind} artifact（provenance 缺失或不匹配）"
            )
        if len(matches) > 1:
            raise DomainValidationError(
                "绑定冲突："
                f"run_id={run_id}、demo_index={demo_index} 匹配到 "
                f"{len(matches)} 个 {resolved_kind} artifact（多个候选），无法唯一绑定"
            )

        artifact = matches[0]
        binding_input = EpisodeBindingInput(
            project_id=scope.project_id,
            artifact_id=artifact.artifact_id,
            episode_id=episode_id,
            episode_version=episode_version,
            demo_index=demo_index,
            episode_manifest_sha256=manifest_sha256,
            binding_schema_version=binding_schema_version,
            bound_at=bound_at,
            bound_by=bound_by,
        )
        return self._binding_service.bind_batch(scope, (binding_input,))


__all__ = ["StreamEpisodeBindingCoordinator"]
