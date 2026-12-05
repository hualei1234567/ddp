"""闭区间帧定位与纳秒半开区间的权威领域规则。"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from app.domain.annotation.errors import DomainValidationError
from app.domain.annotation.validation import check_ns_range, normalized_text


def normalize_frame_span(value: object) -> Mapping[str, object] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping) or set(value) != {"stream_id", "start_frame", "end_frame"}:
        raise DomainValidationError("frame_span 必须包含 stream_id/start_frame/end_frame")
    stream_id = normalized_text(value["stream_id"], "frame_span.stream_id", max_length=128)
    start, end = value["start_frame"], value["end_frame"]
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (start, end)):
        raise DomainValidationError("frame_span 帧号必须为非负整数")
    if start > end:
        raise DomainValidationError("frame_span 起始帧不得大于结束帧")
    return {"stream_id": stream_id, "start_frame": start, "end_frame": end}


def frame_time_range(start_pts: Decimal, next_pts: Decimal) -> dict[str, object]:
    """下一帧 PTS 是末帧的排他边界；不猜测末帧时长。"""
    if not start_pts.is_finite() or not next_pts.is_finite():
        raise DomainValidationError("帧 PTS 必须为有限数字")
    values = (start_pts * 1_000_000_000, next_pts * 1_000_000_000)
    if any(value != value.to_integral_value() for value in values):
        raise DomainValidationError("帧 PTS 无法精确映射为整数纳秒")
    start, end = (int(value) for value in values)
    check_ns_range(start, end, "frame_span")
    return {"start_time_ns": start, "end_time_ns": end, "time_domain": "UTC"}


def assert_no_frame_overlap(
    candidate: Mapping[str, object],
    others: tuple[Mapping[str, object], ...],
    *,
    allow_overlap: bool,
) -> None:
    if allow_overlap:
        return
    for other in others:
        if other["stream_id"] != candidate["stream_id"]:
            continue
        if (
            candidate["start_frame"] <= other["end_frame"]
            and other["start_frame"] <= candidate["end_frame"]
        ):
            raise DomainValidationError("同一视频流的标注帧闭区间重叠")


def policy_allows_frame_overlap(policy: Mapping[str, object]) -> bool:
    """任务的既有 quality_policy 允许显式放行；缺省安全拒绝。"""
    temporal = policy.get("temporal_overlap")
    if temporal is not None and not isinstance(temporal, Mapping):
        raise DomainValidationError("quality_policy.temporal_overlap 必须是对象")
    value = (
        temporal.get("allow_overlap", policy.get("allow_overlap", False))
        if isinstance(temporal, Mapping)
        else policy.get("allow_overlap", False)
    )
    if not isinstance(value, bool):
        raise DomainValidationError("quality_policy.allow_overlap 必须是布尔值")
    return value
