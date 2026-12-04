"""InferenceTask 结果到事件图 AI 建议桥接的单元测试。"""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from app.application.modelops.inference_suggestion_bridge import InferenceSuggestionBridge
from app.domain.identity.models import ProjectScope
from app.domain.modelops.errors import InferenceTaskResultInvalidError
from ddp_data.lerobot.event_graph_adapter import SCHEMA_VERSION

_PROJECT_ID = uuid4()
_EPISODE_ID = uuid4()
_SUBMISSION_ID = uuid4()
_SCOPE = ProjectScope(project_id=_PROJECT_ID, actor_id=_PROJECT_ID)


class _Reader:
    def __init__(self, raw: bytes) -> None:
        self.raw = raw
        self.calls: list[str] = []

    def read(self, object_key: str, *, max_bytes: int) -> bytes:
        self.calls.append(object_key)
        assert len(self.raw) <= max_bytes
        return self.raw


class _Suggestions:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def record_from_model_callback(self, scope, submission_id, command, **kwargs):
        self.calls.append(
            {
                "scope": scope,
                "submission_id": submission_id,
                "command": command,
                **kwargs,
            }
        )
        return list(command.suggestions)


class _Records:
    def __init__(self, episode_id: UUID) -> None:
        self.record = SimpleNamespace(episode_id=episode_id)

    def list_for_submission(self, scope, submission_id):
        assert scope.project_id == _PROJECT_ID
        assert submission_id == _SUBMISSION_ID
        return [self.record]


def _graph() -> dict[str, object]:
    return {
        "schema": SCHEMA_VERSION,
        "episode_id": str(_EPISODE_ID),
        "fps": 25.0,
        "segments": [
            {
                "segment_id": "segment-1",
                "level": "task",
                "label": "pick_and_place",
                "span": {"start_frame": 0, "end_frame": 20},
                "confidence": 0.9,
                "review_state": "auto",
            }
        ],
        "events": [],
        "language": [],
    }


def _event_graph_result(raw: bytes) -> dict[str, object]:
    return {
        "artifact_type": SCHEMA_VERSION,
        "object_key": "inference/project/task/event-graph.json",
        "sha256": f"sha256:{hashlib.sha256(raw).hexdigest()}",
        "size_bytes": len(raw),
        "content_type": "application/json",
        "purpose": "PRE_LABEL",
        "annotation_submission_id": str(_SUBMISSION_ID),
        "episode_id": str(_EPISODE_ID),
        "provenance": {
            "project_id": str(_PROJECT_ID),
            "source_type": "FIXTURE",
            "model_id": "fixture-event-graph-model",
            "model_version": "fixture-1",
            "prompt_version": "fixture-prompt-1",
            "generated_at": "2026-12-03T00:00:00+00:00",
        },
    }


def _task() -> SimpleNamespace:
    return SimpleNamespace(task_id=uuid4(), episode_ids=[_EPISODE_ID])


def _bridge(raw: bytes) -> tuple[InferenceSuggestionBridge, _Reader, _Suggestions]:
    reader = _Reader(raw)
    suggestions = _Suggestions()
    bridge = InferenceSuggestionBridge(
        suggestions=suggestions,  # type: ignore[arg-type]
        records=_Records(_EPISODE_ID),  # type: ignore[arg-type]
        reader=reader,
    )
    return bridge, reader, suggestions


def test_classification_predictions_are_not_treated_as_event_graph() -> None:
    bridge, reader, suggestions = _bridge(b"not-read")

    result = bridge.record(
        scope=_SCOPE,
        task=_task(),  # type: ignore[arg-type]
        event_id="callback-classification-1",
        result_ref={
            "artifact_type": "classification_predictions_v1",
            "object_key": "inference/project/task/predictions.jsonl",
        },
    )

    assert result == []
    assert reader.calls == []
    assert suggestions.calls == []


def test_real_bridge_preserves_purpose_provenance_and_idempotency_key() -> None:
    raw = json.dumps(_graph(), ensure_ascii=False, separators=(",", ":")).encode()
    bridge, reader, suggestions = _bridge(raw)

    result = bridge.record(
        scope=_SCOPE,
        task=_task(),  # type: ignore[arg-type]
        event_id="callback-event-graph-1",
        result_ref=_event_graph_result(raw),
    )

    assert len(result) == 1
    assert reader.calls == ["inference/project/task/event-graph.json"]
    call = suggestions.calls[0]
    assert call["submission_id"] == _SUBMISSION_ID
    assert call["idempotency_key"] == (
        "inference-event-" + hashlib.sha256(b"callback-event-graph-1").hexdigest()
    )
    payload = call["command"].suggestions[0]["suggested_value"]
    assert payload["purpose"] == "PRE_LABEL"
    assert payload["provenance"]["source_type"] == "FIXTURE"
    assert payload["provenance"]["model_id"] == "fixture-event-graph-model"
    assert payload["source_artifact"]["sha256"].startswith("sha256:")


def test_hash_mismatch_is_rejected_before_ai_suggestion_write() -> None:
    raw = json.dumps(_graph(), separators=(",", ":")).encode()
    bridge, reader, suggestions = _bridge(raw)
    result_ref = _event_graph_result(raw)
    result_ref["sha256"] = "sha256:" + "0" * 64

    with pytest.raises(InferenceTaskResultInvalidError, match="Hash"):
        bridge.record(
            scope=_SCOPE,
            task=_task(),  # type: ignore[arg-type]
            event_id="callback-event-graph-2",
            result_ref=result_ref,
        )

    assert reader.calls == ["inference/project/task/event-graph.json"]
    assert suggestions.calls == []


def test_project_provenance_mismatch_is_rejected() -> None:
    raw = json.dumps(_graph(), separators=(",", ":")).encode()
    bridge, reader, suggestions = _bridge(raw)
    result_ref = _event_graph_result(raw)
    result_ref["provenance"]["project_id"] = str(uuid4())  # type: ignore[index]

    with pytest.raises(InferenceTaskResultInvalidError, match="项目"):
        bridge.record(
            scope=_SCOPE,
            task=_task(),  # type: ignore[arg-type]
            event_id="callback-event-graph-3",
            result_ref=result_ref,
        )

    assert reader.calls == []
    assert suggestions.calls == []
