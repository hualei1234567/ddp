"""ProcessingArtifact→Episode 显式绑定领域校验测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.domain.episodes.validation import SHA256_PATTERN
from app.domain.processing.episode_refs import (
    BINDING_SCHEMA_VERSION_MAX_LENGTH,
    ProcessingArtifactEpisodeRef,
)
from app.domain.processing.errors import DomainValidationError

NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
MANIFEST_SHA = f"sha256:{'a' * 64}"


def _binding(**overrides: object) -> ProcessingArtifactEpisodeRef:
    values: dict[str, object] = {
        "project_id": uuid4(),
        "artifact_id": uuid4(),
        "episode_id": uuid4(),
        "episode_version": 1,
        "demo_index": 0,
        "episode_manifest_sha256": MANIFEST_SHA,
        "binding_schema_version": "ddp.processing-artifact-episode-ref/1.0.0",
        "bound_at": NOW,
        "bound_by": uuid4(),
    }
    values.update(overrides)
    return ProcessingArtifactEpisodeRef(**values)  # type: ignore[arg-type]


def test_binding_accepts_strict_uuid_version_index_hash_and_utc() -> None:
    bound_at = datetime(2026, 12, 24, 18, 0, tzinfo=UTC)

    binding = _binding(bound_at=bound_at)

    assert binding.demo_index == 0
    assert binding.episode_version == 1
    assert SHA256_PATTERN.fullmatch(binding.episode_manifest_sha256)
    assert binding.bound_at.tzinfo is UTC


@pytest.mark.parametrize("field", ["project_id", "artifact_id", "episode_id", "bound_by"])
def test_binding_rejects_non_uuid(field: str) -> None:
    with pytest.raises(DomainValidationError, match=f"{field} 必须是 UUID"):
        _binding(**{field: "not-a-uuid"})


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("episode_version", 0, "episode_version 必须是正整数"),
        ("episode_version", True, "episode_version 必须是正整数"),
        ("demo_index", -1, "demo_index 必须是非负整数"),
        ("demo_index", True, "demo_index 必须是非负整数"),
    ],
)
def test_binding_rejects_invalid_index_and_version(
    field: str,
    value: object,
    message: str,
) -> None:
    with pytest.raises(DomainValidationError, match=message):
        _binding(**{field: value})


@pytest.mark.parametrize("value", ["a" * 64, "sha256:" + "A" * 64, "sha256:short"])
def test_binding_requires_episode_manifest_sha256(value: str) -> None:
    with pytest.raises(DomainValidationError, match="episode_manifest_sha256 必须"):
        _binding(episode_manifest_sha256=value)


def test_binding_requires_aware_bound_at() -> None:
    with pytest.raises(DomainValidationError, match="bound_at 必须带时区"):
        _binding(bound_at=datetime(2026, 12, 24, 10, 0))


def test_binding_schema_version_has_existing_text_boundary() -> None:
    with pytest.raises(DomainValidationError, match="binding_schema_version 超过最大长度"):
        _binding(binding_schema_version="v" * (BINDING_SCHEMA_VERSION_MAX_LENGTH + 1))
