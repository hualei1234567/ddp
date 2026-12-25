"""把已验证的 STREAM_EXTRACTION 帧组装成 LeRobot FRAMES 产物。"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from statistics import median
from uuid import UUID

from ddp_data.lerobot.export_writer import TASK_PLACEHOLDER
from ddp_data.lerobot.frame_dataset import write_frame_dataset

from app.application.datasets.frame_artifact_reader import (
    FrameArtifactNoBindingError,
    FrameArtifactReader,
    FrameArtifactReadError,
    FrameArtifactReadResult,
)
from app.domain.datasets.canonical import canonical_json, plain
from app.domain.datasets.enums import ExportLoadableScope
from app.domain.datasets.export_jobs import ExportJob
from app.domain.datasets.exporting import (
    JSON_CONTENT_TYPE,
    NDJSON_CONTENT_TYPE,
    ExportArtifactSpec,
)
from app.domain.datasets.models import DatasetItem
from app.domain.identity.models import ProjectScope

PARQUET_CONTENT_TYPE = "application/x-parquet"
_FRAME_PATHS = frozenset(
    {
        "meta/info.json",
        "meta/tasks.jsonl",
        "meta/episodes.jsonl",
        "meta/episodes_stats.jsonl",
        "meta/stats.json",
    }
)


class FrameExportAssemblyError(ValueError):
    """FRAMES 组装失败；调用方必须把任务收口为 FAILED。"""

    code = "frame_export_assembly_failed"


class FrameExportReadError(FrameExportAssemblyError):
    """保留 Reader 原始错误码、类型、Episode 和消息。"""

    def __init__(self, episode_id: UUID, cause: FrameArtifactReadError) -> None:
        self.episode_id = episode_id
        self.cause = cause
        self.code = cause.code
        super().__init__(f"Episode {episode_id}: {type(cause).__name__}: {cause}")


@dataclass(frozen=True, slots=True)
class FrameExportPlan:
    artifacts: tuple[ExportArtifactSpec, ...]
    fps: float
    total_frames: int
    source_digest: str


def assemble_frame_export(
    scope: ProjectScope,
    items: Sequence[DatasetItem],
    *,
    reader: FrameArtifactReader,
    metadata_artifacts: tuple[ExportArtifactSpec, ...],
    job: ExportJob,
) -> FrameExportPlan | None:
    """尝试读取所有条目的帧；全无绑定返回 ``None`` 以保留旧产物。"""
    ordered = tuple(sorted(items, key=lambda item: (str(item.episode_id), item.item_sha256 or "")))
    results: list[tuple[DatasetItem, FrameArtifactReadResult]] = []
    unbound: list[UUID] = []
    for item in ordered:
        try:
            result = reader.read(scope, item)
        except FrameArtifactNoBindingError:
            unbound.append(item.episode_id)
            continue
        except FrameArtifactReadError as exc:
            raise FrameExportReadError(item.episode_id, exc) from exc
        if result.episode_id != item.episode_id:
            raise FrameExportAssemblyError(
                f"Episode {item.episode_id} 的 Reader 返回了错误归属 {result.episode_id}"
            )
        if not result.frames:
            raise FrameExportAssemblyError(f"Episode {item.episode_id} Reader 返回空帧")
        results.append((item, result))

    if not results:
        return None
    if unbound:
        missing = ", ".join(str(item_id) for item_id in unbound)
        raise FrameExportAssemblyError(f"FRAMES 绑定不完整，未绑定 Episode：{missing}")

    fps = _resolve_fps(result for _, result in results)
    episodes = [
        {
            "frames": [dict(frame) for frame in result.frames],
            "task": TASK_PLACEHOLDER,
            "split": item.split.value if hasattr(item.split, "value") else str(item.split),
        }
        for item, result in results
    ]
    try:
        bundle = write_frame_dataset(
            episodes=episodes,
            fps=fps,
            observation_dim=_vector_dimension(results[0][1].frames[0], "observation"),
            action_dim=_vector_dimension(results[0][1].frames[0], "action"),
        )
    except (TypeError, ValueError) as exc:
        raise FrameExportAssemblyError(f"FRAMES writer 失败：{exc}") from exc

    return FrameExportPlan(
        artifacts=_replace_frame_artifacts(
            metadata_artifacts,
            bundle.files,
            job=job,
            episode_refs=tuple(item.episode_id for item, _ in results),
            total_frames=bundle.total_frames,
            fps=fps,
            source_digest=bundle.source_digest,
        ),
        fps=fps,
        total_frames=bundle.total_frames,
        source_digest=bundle.source_digest,
    )


def _resolve_fps(results: Iterable[FrameArtifactReadResult]) -> float:
    results = tuple(results)
    values = [result.fps for result in results]
    explicit = {float(value) for value in values if value is not None}
    if len(explicit) > 1:
        raise FrameExportAssemblyError(f"FRAMES artifact 的显式 fps 不一致：{sorted(explicit)}")
    if explicit:
        return next(iter(explicit))

    intervals: list[float] = []
    for result in results:
        timestamps = [float(frame["timestamp"]) for frame in result.frames]
        intervals.extend(
            current - previous
            for previous, current in zip(timestamps, timestamps[1:], strict=False)
        )
    positive = [interval for interval in intervals if interval > 0 and math.isfinite(interval)]
    if not positive:
        raise FrameExportAssemblyError("FRAMES artifact 没有足够 timestamp 事实推导 fps")
    fps = 1.0 / median(positive)
    if not math.isfinite(fps) or fps <= 0:
        raise FrameExportAssemblyError("FRAMES artifact 推导出的 fps 非法")
    return fps


def _vector_dimension(frame: Mapping[str, object], name: str) -> int:
    value = frame.get(name)
    if isinstance(value, str | bytes) or not isinstance(value, Sequence):
        raise FrameExportAssemblyError(f"FRAMES 第一个 frame 的 {name} 不是数值序列")
    if not value:
        raise FrameExportAssemblyError(f"FRAMES 第一个 frame 的 {name} 为空")
    return len(value)


def _replace_frame_artifacts(
    metadata_artifacts: tuple[ExportArtifactSpec, ...],
    frame_files: Mapping[str, bytes],
    *,
    job: ExportJob,
    episode_refs: tuple[UUID, ...],
    total_frames: int,
    fps: float,
    source_digest: str,
) -> tuple[ExportArtifactSpec, ...]:
    base = {artifact.path: artifact for artifact in metadata_artifacts}
    if not _FRAME_PATHS.issubset(frame_files):
        missing = sorted(_FRAME_PATHS.difference(frame_files))
        raise FrameExportAssemblyError(f"FRAMES writer 缺少必需产物：{missing}")

    replacements: dict[str, ExportArtifactSpec] = {}
    for path, data in frame_files.items():
        if path == "meta/info.json":
            data = _frame_info_bytes(
                base[path].data,
                data,
                job=job,
                total_frames=total_frames,
                fps=fps,
                source_digest=source_digest,
            )
        replacements[path] = ExportArtifactSpec(
            path=path,
            data=data,
            content_type=_content_type(path),
            episode_refs=episode_refs,
        )

    sidecar = base.get("ddp/sidecar.json")
    if sidecar is None:
        raise FrameExportAssemblyError("旧导出产物缺少 ddp/sidecar.json")
    replacements[sidecar.path] = ExportArtifactSpec(
        path=sidecar.path,
        data=_frame_sidecar_bytes(
            sidecar.data,
            job=job,
            total_frames=total_frames,
            fps=fps,
            source_digest=source_digest,
        ),
        content_type=sidecar.content_type,
        episode_refs=sidecar.episode_refs,
        sidecar=True,
    )
    return tuple(sorted((base | replacements).values(), key=lambda artifact: artifact.path))


def _frame_info_bytes(
    base_data: bytes,
    frame_data: bytes,
    *,
    job: ExportJob,
    total_frames: int,
    fps: float,
    source_digest: str,
) -> bytes:
    base = _json_object(base_data, "旧 meta/info.json")
    frame = _json_object(frame_data, "FRAMES writer meta/info.json")
    base.update(frame)
    status = _enum_value(job.verification_status)
    base.update(
        {
            "loadable_scope": ExportLoadableScope.FRAMES.value,
            "verification_status": status,
            "frame_level_mapping": True,
            "total_frames": total_frames,
            "fps": fps,
            "source_digest": source_digest,
        }
    )
    ddp = dict(base.get("ddp") or {})
    ddp.update(
        {
            "loadable_scope": ExportLoadableScope.FRAMES.value,
            "verification_status": status,
            "frame_level_mapping": True,
            "fps_source": "MEASURED_FROM_FRAMES",
            "source_digest": source_digest,
        }
    )
    ddp.pop("nominal_fps", None)
    ddp.pop("loader_probe", None)
    base["ddp"] = ddp
    return canonical_json(plain(base)).encode("utf-8")


def _frame_sidecar_bytes(
    data: bytes,
    *,
    job: ExportJob,
    total_frames: int,
    fps: float,
    source_digest: str,
) -> bytes:
    sidecar = _json_object(data, "旧 ddp/sidecar.json")
    sidecar.update(
        {
            "loadable_scope": ExportLoadableScope.FRAMES.value,
            "verification_status": _enum_value(job.verification_status),
            "frame_level_mapping": True,
            "total_frames": total_frames,
            "fps": fps,
            "fps_source": "MEASURED_FROM_FRAMES",
            "source_digest": source_digest,
        }
    )
    sidecar.pop("nominal_fps", None)
    sidecar.pop("loader_probe", None)
    return canonical_json(plain(sidecar)).encode("utf-8")


def _json_object(data: bytes, label: str) -> dict[str, object]:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FrameExportAssemblyError(f"{label} 非法") from exc
    if not isinstance(value, dict):
        raise FrameExportAssemblyError(f"{label} 必须是 JSON 对象")
    return value


def _content_type(path: str) -> str:
    if path.endswith(".parquet"):
        return PARQUET_CONTENT_TYPE
    if path.endswith(".json"):
        return JSON_CONTENT_TYPE
    return NDJSON_CONTENT_TYPE


def _enum_value(value: object) -> str:
    return value.value if hasattr(value, "value") else str(value)


__all__ = [
    "FrameExportAssemblyError",
    "FrameExportPlan",
    "FrameExportReadError",
    "assemble_frame_export",
]
