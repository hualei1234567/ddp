"""ProcessingArtifact 到 Episode 的显式绑定领域实体。

绑定行是 ``demo_index -> Episode`` 的权威选择记录。它不读取 RawAsset，也不
依赖 ORM；NDJSON 中携带的绑定信息只能在后续流程作为校验副本使用。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from app.domain.processing.validation import (
    aware_datetime,
    non_negative_int,
    positive_int,
    required_text,
    required_uuid,
    validate_sha256,
)

BINDING_SCHEMA_VERSION_MAX_LENGTH = 64


@dataclass(frozen=True, slots=True)
class ProcessingArtifactEpisodeRef:
    """一条不可变的产物 demo 到 Episode 版本绑定记录。

    ``demo_index`` 在同一项目内的同一 artifact 上必须唯一；这个跨行不变量由
    数据库复合主键兜底，领域实体只负责字段级合法性与时间/hash 语义。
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
        for name in ("project_id", "artifact_id", "episode_id", "bound_by"):
            object.__setattr__(self, name, required_uuid(getattr(self, name), name))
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


__all__ = ["BINDING_SCHEMA_VERSION_MAX_LENGTH", "ProcessingArtifactEpisodeRef"]
