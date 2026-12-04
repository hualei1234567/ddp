"""把已验签的具身事件图结果登记为 AI 建议。

本模块不是新的任务系统。它只在既有模型回调的 ``inference.completed`` 事件中被调用，并且只接受
明确声明为 ``embodied_event_graph_v1`` 的不可变对象。当前 local-adapter 输出的
分类 ``predictions.jsonl`` 不会进入本桥接，避免把分类结果伪装成事件图或 VLM 输出。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Protocol
from uuid import UUID

from ddp_data.lerobot.event_graph_adapter import (
    SCHEMA_VERSION,
    convert_event_graph_to_suggestions,
)

from app.application.annotation.ai_suggestions import AnnotationAiSuggestionUseCases
from app.application.annotation.commands import NewAiSuggestions
from app.application.annotation.ports import AnnotationRecordRepository
from app.domain.annotation.ai_suggestion import AiSuggestion
from app.domain.annotation.errors import ResourceNotFoundError
from app.domain.identity.models import ProjectScope
from app.domain.modelops.errors import InferenceTaskResultInvalidError
from app.domain.modelops.models import InferenceTask
from app.domain.modelops.references import validate_result_reference

_MAX_RESULT_BYTES = 64 * 1024 * 1024
_REQUIRED_PROVENANCE = (
    "project_id",
    "source_type",
    "model_id",
    "model_version",
    "prompt_version",
)
_SOURCE_TYPES = frozenset({"REAL_MODEL", "FIXTURE", "MOCK"})
_PURPOSE = "PRE_LABEL"


class InferenceResultReader(Protocol):
    def read(self, object_key: str, *, max_bytes: int) -> bytes: ...


class InferenceSuggestionBridge:
    """校验事件图产物并复用标注建议用例登记结果。"""

    def __init__(
        self,
        *,
        suggestions: AnnotationAiSuggestionUseCases,
        records: AnnotationRecordRepository,
        reader: InferenceResultReader,
        max_result_bytes: int = _MAX_RESULT_BYTES,
    ) -> None:
        if max_result_bytes <= 0:
            raise ValueError("max_result_bytes 必须为正数")
        self._suggestions = suggestions
        self._records = records
        self._reader = reader
        self._max_result_bytes = max_result_bytes

    @staticmethod
    def handles(result_ref: Mapping[str, object] | None) -> bool:
        """只有显式事件图产物才进入桥接；其它结果由原有推理链处理。"""
        return isinstance(result_ref, Mapping) and result_ref.get("artifact_type") == SCHEMA_VERSION

    def record(
        self,
        *,
        scope: ProjectScope,
        task: InferenceTask,
        event_id: str,
        result_ref: dict[str, object] | None,
    ) -> list[AiSuggestion]:
        if not self.handles(result_ref):
            return []
        reference = validate_result_reference(result_ref)
        object_key = self._required_text(reference.get("object_key"), "object_key")
        expected_sha = self._required_text(reference.get("sha256"), "sha256")
        size_bytes = reference.get("size_bytes")
        if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes <= 0:
            raise InferenceTaskResultInvalidError("事件图 result_ref.size_bytes 必须为正整数")
        if size_bytes > self._max_result_bytes:
            raise InferenceTaskResultInvalidError("事件图结果超过读取大小上限")
        if reference.get("content_type") not in {None, "application/json"}:
            raise InferenceTaskResultInvalidError(
                "事件图 result_ref.content_type 必须是 application/json"
            )
        if reference.get("purpose") != _PURPOSE:
            raise InferenceTaskResultInvalidError("事件图结果 purpose 必须是 PRE_LABEL")

        provenance = self._provenance(reference.get("provenance"), scope)
        submission_id = self._uuid(
            reference.get("annotation_submission_id"), "annotation_submission_id"
        )
        raw = self._reader.read(object_key, max_bytes=self._max_result_bytes)
        if len(raw) != size_bytes:
            raise InferenceTaskResultInvalidError("事件图对象大小与 result_ref 不一致")
        actual_sha = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        if actual_sha != expected_sha:
            raise InferenceTaskResultInvalidError("事件图对象 Hash 与 result_ref 不一致")
        graph = self._parse_graph(raw)
        episode_id = self._uuid(graph.get("episode_id"), "事件图 episode_id")
        if episode_id not in set(task.episode_ids or []):
            raise InferenceTaskResultInvalidError("事件图 Episode 不属于当前推理任务")
        declared_episode = reference.get("episode_id")
        if (
            declared_episode is not None
            and self._uuid(declared_episode, "episode_id") != episode_id
        ):
            raise InferenceTaskResultInvalidError("result_ref episode_id 与事件图不一致")

        records = [
            item
            for item in self._records.list_for_submission(scope, submission_id)
            if item.episode_id == episode_id
        ]
        if len(records) != 1:
            raise ResourceNotFoundError("事件图对应的标注记录", episode_id)

        generated_at = provenance.get("generated_at")
        generated_at_text = generated_at if isinstance(generated_at, str) else None
        try:
            rows = convert_event_graph_to_suggestions(
                graph,
                model_id=str(provenance["model_id"]),
                model_version=str(provenance["model_version"]),
                prompt_version=str(provenance["prompt_version"]),
                generated_at=generated_at_text,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise InferenceTaskResultInvalidError("事件图内容校验失败") from exc
        enriched = [
            self._with_provenance(
                row,
                purpose=_PURPOSE,
                provenance=provenance,
                result_ref=reference,
            )
            for row in rows
        ]
        if not enriched:
            return []
        return self._suggestions.record_from_model_callback(
            scope,
            submission_id,
            NewAiSuggestions(suggestions=tuple(enriched)),
            event_id=event_id,
            idempotency_key=self._idempotency_key(event_id),
            path=f"/internal/model-adapter-callbacks/{event_id}/ai-suggestions",
        )

    @staticmethod
    def _idempotency_key(event_id: str) -> str:
        digest = hashlib.sha256(event_id.encode("utf-8")).hexdigest()
        return f"inference-event-{digest}"

    @staticmethod
    def _required_text(value: object, field_name: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise InferenceTaskResultInvalidError(f"事件图 result_ref.{field_name} 不能为空")
        return value.strip()

    @staticmethod
    def _uuid(value: object, field_name: str) -> UUID:
        try:
            return UUID(str(value))
        except (TypeError, ValueError) as exc:
            raise InferenceTaskResultInvalidError(f"{field_name} 必须是合法 UUID") from exc

    @classmethod
    def _provenance(cls, value: object, scope: ProjectScope) -> dict[str, object]:
        if not isinstance(value, Mapping):
            raise InferenceTaskResultInvalidError("事件图必须提供 provenance 对象")
        missing = [key for key in _REQUIRED_PROVENANCE if not cls._has_text(value.get(key))]
        if missing:
            raise InferenceTaskResultInvalidError("事件图 provenance 缺少：" + "、".join(missing))
        project_id = cls._uuid(value["project_id"], "provenance.project_id")
        if project_id != scope.project_id:
            raise InferenceTaskResultInvalidError("事件图 provenance.project_id 与任务项目不一致")
        source_type = str(value["source_type"])
        if source_type not in _SOURCE_TYPES:
            raise InferenceTaskResultInvalidError("事件图 provenance.source_type 取值非法")
        return {str(key): item for key, item in value.items()}

    @staticmethod
    def _has_text(value: object) -> bool:
        return isinstance(value, str) and bool(value.strip())

    @staticmethod
    def _parse_graph(raw: bytes) -> Mapping[str, object]:
        try:
            graph = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise InferenceTaskResultInvalidError("事件图对象不是合法 JSON") from exc
        if not isinstance(graph, Mapping) or graph.get("schema") != SCHEMA_VERSION:
            raise InferenceTaskResultInvalidError("事件图 schema 必须是 embodied_event_graph_v1")
        for field_name in ("segments", "events", "outcomes", "language"):
            items = graph.get(field_name, ())
            if items is None:
                continue
            if not isinstance(items, list | tuple) or any(
                not isinstance(item, Mapping) for item in items
            ):
                raise InferenceTaskResultInvalidError(f"事件图 {field_name} 必须是对象数组")
        return graph

    @staticmethod
    def _with_provenance(
        row: dict[str, object],
        *,
        purpose: str,
        provenance: Mapping[str, object],
        result_ref: Mapping[str, object],
    ) -> dict[str, object]:
        value = row.get("suggested_value")
        if not isinstance(value, Mapping):
            raise InferenceTaskResultInvalidError("事件图转换结果缺 suggested_value")
        enriched = dict(row)
        enriched["suggested_value"] = {
            **dict(value),
            "purpose": purpose,
            "provenance": {
                "project_id": str(provenance["project_id"]),
                "source_type": provenance["source_type"],
                "model_id": provenance["model_id"],
                "model_version": provenance["model_version"],
                "prompt_version": provenance["prompt_version"],
                **(
                    {"generated_at": provenance["generated_at"]}
                    if "generated_at" in provenance
                    else {}
                ),
            },
            "source_artifact": {
                "artifact_type": SCHEMA_VERSION,
                "object_key": result_ref["object_key"],
                "sha256": result_ref["sha256"],
            },
        }
        return enriched


__all__ = ["InferenceResultReader", "InferenceSuggestionBridge"]
