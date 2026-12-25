"""只读读取已绑定的逐帧 ``STREAM_EXTRACTION`` artifact。

这个适配器只消费处理产物目录、显式 Episode 绑定和对象存储，不创建任何
ExportJob/ExportArtifact，也不从 ``source_ref`` 或对象 key 猜 Episode 归属。
归属必须先由 ``ProcessingArtifactEpisodeRef`` 唯一确定；对象内容则交给既有
``parse_stream_extraction_ndjson`` 做严格校验。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol, TypeAlias
from uuid import UUID

from app.application.processing.ports import ObjectMissingError, StageArtifactStore
from app.domain.datasets.models import DatasetItem
from app.domain.episodes.models import Episode
from app.domain.identity.models import ProjectScope
from app.domain.processing.artifacts import ProcessingArtifact
from app.domain.processing.enums import ProcessingStage
from app.domain.processing.episode_refs import ProcessingArtifactEpisodeRef


class FrameArtifactReadError(ValueError):
    """逐帧 artifact 读取失败；所有失败都拒绝返回部分或伪造帧。"""

    code = "frame_artifact_read_failed"


class FrameArtifactNoBindingError(FrameArtifactReadError):
    code = "frame_artifact_binding_missing"


class FrameArtifactAmbiguousBindingError(FrameArtifactReadError):
    code = "frame_artifact_binding_ambiguous"


class FrameArtifactProjectMismatchError(FrameArtifactReadError):
    code = "frame_artifact_project_mismatch"


class FrameArtifactBindingMismatchError(FrameArtifactReadError):
    code = "frame_artifact_binding_mismatch"


class FrameArtifactMetadataError(FrameArtifactReadError):
    code = "frame_artifact_metadata_invalid"


class FrameArtifactObjectMissingError(FrameArtifactReadError):
    code = "frame_artifact_object_missing"


class FrameArtifactSizeMismatchError(FrameArtifactReadError):
    code = "frame_artifact_size_mismatch"


class FrameArtifactHashMismatchError(FrameArtifactReadError):
    code = "frame_artifact_hash_mismatch"


class FrameArtifactParserError(FrameArtifactReadError):
    code = "frame_artifact_parser_failed"


class FrameArtifactTemporalProvenanceError(FrameArtifactReadError):
    code = "frame_artifact_temporal_provenance_unverified"


class TemporalProvenanceStatus(StrEnum):
    VERIFIED_EXPLICIT = "VERIFIED_EXPLICIT"
    VERIFIED_SOURCE_TIMESTAMP = "VERIFIED_SOURCE_TIMESTAMP"
    UNVERIFIED = "UNVERIFIED"
    UNVERIFIED_DERIVED_FROM_FPS = "UNVERIFIED_DERIVED_FROM_FPS"


class FrameArtifactBindingRepository(Protocol):
    """读取 Episode 的显式绑定；实现必须由服务端 scope 过滤项目。"""

    def list_episode_refs_by_episode(
        self,
        scope: ProjectScope,
        episode_id: UUID,
    ) -> list[ProcessingArtifactEpisodeRef]: ...


class FrameArtifactRepository(Protocol):
    """读取产物元数据；不声明任何写操作。"""

    def get(self, scope: ProjectScope, artifact_id: UUID) -> ProcessingArtifact | None: ...


EpisodeSubject: TypeAlias = UUID | DatasetItem | Episode


@dataclass(frozen=True, slots=True)
class FrameArtifactReadResult:
    """已验证的单 Episode 逐帧读取结果。"""

    episode_id: UUID
    artifact_id: UUID
    demo_index: int
    source_object_key: str
    source_sha256: str
    frames: tuple[Mapping[str, object], ...]
    fps: float | None
    fps_provenance: TemporalProvenanceStatus
    timestamp_provenance: TemporalProvenanceStatus


class FrameArtifactReader(Protocol):
    """应用层逐帧读取端口；只读且不产生任何导出产物。"""

    def read(
        self,
        scope: ProjectScope,
        subject: EpisodeSubject,
    ) -> FrameArtifactReadResult: ...


class FrameArtifactReaderService:
    """从唯一显式绑定中读取并校验一个 Episode 的逐帧 artifact。"""

    def __init__(
        self,
        bindings: FrameArtifactBindingRepository,
        artifacts: FrameArtifactRepository,
        store: StageArtifactStore,
    ) -> None:
        self._bindings = bindings
        self._artifacts = artifacts
        self._store = store

    def read(
        self,
        scope: ProjectScope,
        subject: EpisodeSubject,
    ) -> FrameArtifactReadResult:
        episode_id, expected_version, expected_manifest = self._subject_facts(scope, subject)
        refs = self._bindings.list_episode_refs_by_episode(scope, episode_id)
        ref = self._select_unique_ref(scope, episode_id, refs)
        self._validate_subject_binding(ref, expected_version, expected_manifest)

        artifact = self._artifacts.get(scope, ref.artifact_id)
        if artifact is None:
            raise FrameArtifactMetadataError("显式绑定指向的 artifact 不存在或不属于当前项目")
        if artifact.project_id != scope.project_id:
            raise FrameArtifactProjectMismatchError("artifact 不属于当前项目")
        if artifact.kind != "STREAM_EXTRACTION":
            raise FrameArtifactMetadataError(
                f"artifact kind 不符：要求 STREAM_EXTRACTION，实际为 {artifact.kind}"
            )
        if artifact.stage != ProcessingStage.STREAM_EXTRACTION.value:
            raise FrameArtifactMetadataError(
                f"artifact stage 不符：要求 STREAM_EXTRACTION，实际为 {artifact.stage}"
            )
        if artifact.provenance.get("demo_index") not in (None, ref.demo_index):
            raise FrameArtifactMetadataError("artifact provenance 的 demo_index 与绑定不一致")
        if artifact.size_bytes <= 0:
            raise FrameArtifactMetadataError("逐帧 artifact 的 size_bytes 必须为正数")
        if artifact.checksum_sha256 is None:
            raise FrameArtifactMetadataError("逐帧 artifact 缺少 checksum_sha256，拒绝读取")

        data = self._read_object(artifact)
        actual_hash = hashlib.sha256(data).hexdigest()
        if actual_hash != artifact.checksum_sha256:
            raise FrameArtifactHashMismatchError("artifact 内容 checksum_sha256 与目录元数据不一致")

        explicit_fps = _explicit_fps(artifact.provenance)
        parser_fps = explicit_fps if explicit_fps is not None else 1.0
        try:
            frames = _parse_frames(data, fps=parser_fps)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            message = str(exc)
            if "不含动作源" in message:
                raise FrameArtifactParserError(f"逐帧 artifact 缺少 action：{message}") from exc
            raise FrameArtifactParserError(f"逐帧 artifact 解析失败：{message}") from exc

        has_source_timestamps = _has_complete_source_timestamps(data, len(frames))
        if explicit_fps is None and not has_source_timestamps:
            raise FrameArtifactTemporalProvenanceError(
                "artifact 未提供可证明的 fps，且 observation 未提供完整源 timestamp_ns"
            )

        return FrameArtifactReadResult(
            episode_id=episode_id,
            artifact_id=artifact.artifact_id,
            demo_index=ref.demo_index,
            source_object_key=artifact.object_key,
            source_sha256=actual_hash,
            frames=tuple(dict(frame) for frame in frames),
            fps=explicit_fps,
            fps_provenance=(
                TemporalProvenanceStatus.VERIFIED_EXPLICIT
                if explicit_fps is not None
                else TemporalProvenanceStatus.UNVERIFIED
            ),
            timestamp_provenance=(
                TemporalProvenanceStatus.VERIFIED_SOURCE_TIMESTAMP
                if has_source_timestamps
                else TemporalProvenanceStatus.UNVERIFIED_DERIVED_FROM_FPS
            ),
        )

    @staticmethod
    def _subject_facts(
        scope: ProjectScope,
        subject: EpisodeSubject,
    ) -> tuple[UUID, int | None, str | None]:
        if isinstance(subject, UUID):
            return subject, None, None
        if isinstance(subject, DatasetItem | Episode):
            if subject.project_id != scope.project_id:
                raise FrameArtifactProjectMismatchError("Episode/DatasetItem 不属于当前项目")
            manifest = (
                subject.manifest_sha256
                if isinstance(subject, DatasetItem)
                else subject.manifest_sha256
            )
            return subject.episode_id, subject.episode_version, manifest
        raise TypeError("subject 必须是 episode_id、DatasetItem 或 Episode")

    @staticmethod
    def _select_unique_ref(
        scope: ProjectScope,
        episode_id: UUID,
        refs: list[ProcessingArtifactEpisodeRef],
    ) -> ProcessingArtifactEpisodeRef:
        if not refs:
            raise FrameArtifactNoBindingError(f"Episode {episode_id} 没有显式 artifact 绑定")
        if len(refs) != 1:
            raise FrameArtifactAmbiguousBindingError(
                f"Episode {episode_id} 存在 {len(refs)} 个 artifact 绑定，要求唯一"
            )
        ref = refs[0]
        if ref.project_id != scope.project_id or ref.episode_id != episode_id:
            raise FrameArtifactProjectMismatchError("绑定不属于当前项目或目标 Episode")
        return ref

    @staticmethod
    def _validate_subject_binding(
        ref: ProcessingArtifactEpisodeRef,
        expected_version: int | None,
        expected_manifest: str | None,
    ) -> None:
        if expected_version is not None and ref.episode_version != expected_version:
            raise FrameArtifactBindingMismatchError("绑定的 episode_version 与输入事实不一致")
        if expected_manifest is not None and ref.episode_manifest_sha256 != expected_manifest:
            raise FrameArtifactBindingMismatchError("绑定的 episode manifest hash 与输入事实不一致")

    def _read_object(self, artifact: ProcessingArtifact) -> bytes:
        try:
            data = self._store.read_bytes(
                artifact.object_key,
                # 目录中的 size_bytes 是本次有界读取的上限；回读后仍必须逐字节对账。
                max_bytes=artifact.size_bytes,
            )
        except ObjectMissingError as exc:
            raise FrameArtifactObjectMissingError(
                f"artifact 对象不存在：{artifact.object_key}"
            ) from exc
        if len(data) != artifact.size_bytes:
            raise FrameArtifactSizeMismatchError(
                f"artifact 实际字节数 {len(data)} != 元数据 size_bytes {artifact.size_bytes}"
            )
        return data


def _explicit_fps(provenance: Mapping[str, object]) -> float | None:
    raw = provenance.get("fps")
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise FrameArtifactTemporalProvenanceError("artifact provenance.fps 不是有效正数")
    value = float(raw)
    if not math.isfinite(value) or value <= 0:
        raise FrameArtifactTemporalProvenanceError("artifact provenance.fps 不是有效正数")
    return value


def _parse_frames(data: bytes, *, fps: float) -> list[dict[str, Any]]:
    from ddp_data.lerobot.frame_dataset import parse_stream_extraction_ndjson

    return parse_stream_extraction_ndjson(data, fps=fps)


def _has_complete_source_timestamps(data: bytes, frame_count: int) -> bool:
    """判断 observation 是否每帧都有源 timestamp_ns，不推导或估算 FPS。"""
    observations = 0
    for raw_line in data.decode("utf-8").splitlines()[1:]:
        if not raw_line.strip():
            continue
        row = json.loads(raw_line)
        if isinstance(row, Mapping) and row.get("type") == "observation":
            observations += 1
            timestamp = row.get("timestamp_ns")
            if isinstance(timestamp, bool) or not isinstance(timestamp, int | str):
                return False
            try:
                int(timestamp)
            except (TypeError, ValueError, OverflowError):
                return False
    return observations == frame_count and frame_count > 0


__all__ = [
    "FrameArtifactAmbiguousBindingError",
    "FrameArtifactBindingMismatchError",
    "FrameArtifactBindingRepository",
    "FrameArtifactHashMismatchError",
    "FrameArtifactMetadataError",
    "FrameArtifactNoBindingError",
    "FrameArtifactObjectMissingError",
    "FrameArtifactParserError",
    "FrameArtifactProjectMismatchError",
    "FrameArtifactReadError",
    "FrameArtifactReadResult",
    "FrameArtifactReader",
    "FrameArtifactReaderService",
    "FrameArtifactRepository",
    "FrameArtifactSizeMismatchError",
    "FrameArtifactTemporalProvenanceError",
    "TemporalProvenanceStatus",
]
