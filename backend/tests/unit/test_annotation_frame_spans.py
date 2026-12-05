"""服务端帧闭区间与纳秒半开区间的领域规则。"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import pytest
from app.domain.annotation.errors import DomainValidationError
from app.domain.annotation.frame_spans import (
    assert_no_frame_overlap,
    frame_time_range,
    normalize_frame_span,
    policy_allows_frame_overlap,
)
from app.domain.annotation.submission import AnnotationRecord, LabelValue, compute_records_digest


def _span(start: int, end: int, stream: str = "front") -> dict[str, object]:
    return {"stream_id": stream, "start_frame": start, "end_frame": end}


def test_adjacent_closed_intervals_pass_shared_frame_fails_other_stream_passes() -> None:
    previous = _span(48, 60)
    assert_no_frame_overlap(_span(61, 70), (previous,), allow_overlap=False)
    assert_no_frame_overlap(_span(60, 70, "wrist"), (previous,), allow_overlap=False)
    with pytest.raises(DomainValidationError, match="重叠"):
        assert_no_frame_overlap(_span(60, 70), (previous,), allow_overlap=False)
    assert_no_frame_overlap(_span(60, 70), (previous,), allow_overlap=True)


def test_normalize_frame_span_and_exact_nanosecond_boundaries() -> None:
    assert normalize_frame_span(_span(48, 60)) == _span(48, 60)
    assert frame_time_range(Decimal("0.000001480"), Decimal("0.000001610")) == {
        "start_time_ns": 1480,
        "end_time_ns": 1610,
        "time_domain": "UTC",
    }
    for invalid in (_span(61, 60), _span(True, 3), _span(-1, 3)):
        with pytest.raises(DomainValidationError):
            normalize_frame_span(invalid)
    with pytest.raises(DomainValidationError, match="精确"):
        frame_time_range(Decimal("0.0000000001"), Decimal("0.000000002"))
    with pytest.raises(DomainValidationError):
        frame_time_range(Decimal("0.000000002"), Decimal("0.000000002"))


def test_task_overlap_policy_must_be_explicit_boolean() -> None:
    assert policy_allows_frame_overlap({"allow_overlap": True})
    assert policy_allows_frame_overlap({"temporal_overlap": {"allow_overlap": True}})
    assert not policy_allows_frame_overlap({})
    with pytest.raises(DomainValidationError):
        policy_allows_frame_overlap({"allow_overlap": "true"})


def test_frame_span_participates_in_record_and_submission_digest() -> None:
    record = AnnotationRecord(
        annotation_id=uuid4(),
        annotation_lineage_id=uuid4(),
        annotation_version=1,
        project_id=uuid4(),
        submission_id=uuid4(),
        episode_id=uuid4(),
        episode_version=1,
        task_id=uuid4(),
        schema_id=uuid4(),
        schema_version=1,
        labels=(LabelValue("action", "PICK"),),
    )
    framed = replace(record, frame_span=_span(48, 60), record_sha256=None)
    assert framed.record_sha256 != record.record_sha256
    assert compute_records_digest((framed,)) != compute_records_digest((record,))
    assert replace(record, record_sha256=record.record_sha256).record_sha256 == record.record_sha256
