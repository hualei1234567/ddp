"""服务端视频帧边界的纯领域规则。

本模块不读取对象存储，也不依赖 ORM。它只校验解码器提供的帧索引事实，确保
服务端生成的帧序号、数量和 PTS 边界可作为后续 Canonical/time-alignment 的输入。
客户端、模型或浏览器不得通过本模块覆盖这些事实。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Protocol


class FrameLike(Protocol):
    """解码帧所需的最小结构，避免领域层依赖应用层 ``DecodedFrame``。"""

    index: int
    pts_time: float | None
    decode_status: str


class FrameBoundaryError(ValueError):
    """帧序列不满足服务端权威边界规则。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class FrameBoundaryReport:
    """一条视频流的帧边界事实。"""

    expected_frame_count: int | None
    actual_frame_count: int
    first_pts_seconds: Decimal | None
    last_pts_seconds: Decimal | None
    failed_frame_count: int

    @property
    def count_matches(self) -> bool:
        return (
            self.expected_frame_count is None
            or self.expected_frame_count == self.actual_frame_count
        )


def validate_frame_boundaries(
    frames: tuple[FrameLike, ...],
    *,
    expected_frame_count: int | None = None,
) -> FrameBoundaryReport:
    """校验单流解码结果并返回服务端边界事实。

    规则：帧序号必须从 0 连续递增；若有源 manifest，则实际数量必须完全匹配；
    PTS 必须是有限数字且按非递减顺序；失败帧保留在实际数量中，不能静默丢弃。
    ``None`` PTS 允许保留（例如解码器无法提供时间），但不会被当成 0。
    """
    if expected_frame_count is not None and (
        isinstance(expected_frame_count, bool) or expected_frame_count <= 0
    ):
        raise FrameBoundaryError(
            "expected_frame_count_invalid", "expected_frame_count 必须是正整数"
        )

    previous_pts: Decimal | None = None
    first_pts: Decimal | None = None
    last_pts: Decimal | None = None
    failed_count = 0
    for expected_index, frame in enumerate(frames):
        if isinstance(frame.index, bool) or frame.index != expected_index:
            raise FrameBoundaryError(
                "frame_index_non_contiguous",
                f"帧序号必须连续：期望 {expected_index}，实际 {frame.index}",
            )
        if frame.decode_status not in {"OK", "DECODE_ERROR", "SKIPPED"}:
            raise FrameBoundaryError(
                "frame_decode_status_invalid",
                f"帧 {frame.index} 的 decode_status 不受支持",
            )
        if frame.decode_status != "OK":
            failed_count += 1
        if frame.pts_time is None:
            continue
        if isinstance(frame.pts_time, bool) or not isinstance(frame.pts_time, int | float):
            raise FrameBoundaryError("frame_pts_invalid", f"帧 {frame.index} 的 PTS 不是数字")
        if isinstance(frame.pts_time, float) and not math.isfinite(frame.pts_time):
            raise FrameBoundaryError("frame_pts_invalid", f"帧 {frame.index} 的 PTS 不是有限数字")
        try:
            pts = Decimal(str(frame.pts_time))
        except InvalidOperation:
            raise FrameBoundaryError(
                "frame_pts_invalid", f"帧 {frame.index} 的 PTS 无法解析"
            ) from None
        if not pts.is_finite() or pts < 0:
            raise FrameBoundaryError("frame_pts_invalid", f"帧 {frame.index} 的 PTS 无效")
        if previous_pts is not None and pts < previous_pts:
            raise FrameBoundaryError(
                "frame_pts_not_monotonic",
                f"帧 {frame.index} 的 PTS 早于前一帧",
            )
        first_pts = pts if first_pts is None else first_pts
        previous_pts = pts
        last_pts = pts

    actual_count = len(frames)
    if actual_count == 0:
        raise FrameBoundaryError("frame_count_zero", "视频流未产生任何服务端帧")
    if expected_frame_count is not None and actual_count != expected_frame_count:
        raise FrameBoundaryError(
            "frame_count_mismatch",
            f"服务端实际帧数 {actual_count} 与源 manifest 期望 {expected_frame_count} 不一致",
        )
    return FrameBoundaryReport(
        expected_frame_count=expected_frame_count,
        actual_frame_count=actual_count,
        first_pts_seconds=first_pts,
        last_pts_seconds=last_pts,
        failed_frame_count=failed_count,
    )


__all__ = ["FrameBoundaryError", "FrameBoundaryReport", "validate_frame_boundaries"]
