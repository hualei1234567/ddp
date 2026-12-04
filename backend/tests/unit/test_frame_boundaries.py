"""服务端帧边界领域规则测试。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import pytest
from app.domain.processing.frame_boundaries import (
    FrameBoundaryError,
    validate_frame_boundaries,
)


@dataclass(frozen=True)
class Frame:
    index: int
    pts_time: float | None
    decode_status: str = "OK"


def test_validates_contiguous_frames_and_counts_failed_frames() -> None:
    report = validate_frame_boundaries(
        (
            Frame(0, 0.0),
            Frame(1, 0.1, "DECODE_ERROR"),
        ),
        expected_frame_count=2,
    )

    assert report.actual_frame_count == 2
    assert report.failed_frame_count == 1
    assert report.first_pts_seconds == Decimal("0.0")
    assert report.last_pts_seconds == Decimal("0.1")
    assert report.count_matches is True


@pytest.mark.parametrize(
    ("frames", "code"),
    [
        ((Frame(1, 0.0),), "frame_index_non_contiguous"),
        ((Frame(0, 0.1), Frame(1, 0.0)), "frame_pts_not_monotonic"),
        ((Frame(0, float("nan")),), "frame_pts_invalid"),
        ((Frame(0, 0.0, "UNKNOWN"),), "frame_decode_status_invalid"),
    ],
)
def test_invalid_frame_boundaries_fail_closed(frames: tuple[Frame, ...], code: str) -> None:
    with pytest.raises(FrameBoundaryError) as error:
        validate_frame_boundaries(frames)

    assert error.value.code == code


def test_manifest_count_mismatch_is_rejected() -> None:
    with pytest.raises(FrameBoundaryError, match="期望 3") as error:
        validate_frame_boundaries((Frame(0, 0.0), Frame(1, 0.1)), expected_frame_count=3)

    assert error.value.code == "frame_count_mismatch"


def test_empty_decode_is_not_success() -> None:
    with pytest.raises(FrameBoundaryError) as error:
        validate_frame_boundaries(())

    assert error.value.code == "frame_count_zero"
