"""跨模态时间误差分布分析（V61-007 方案 1）。

给定两路时间序列（如视频帧 PTS 纳秒序列与状态/动作流时间戳纳秒序列），
计算逐帧时间偏差的统计分布（均值、最大值、P50/P95/P99、系统性有符号偏移、
漂移斜率 ppm），并按容忍阈值判定对齐状态。

**红线**
- 任一序列为空，或严格逐索引配对模式下长度不等 → ``UNKNOWN``（判不了就是判不了）；
- 纯函数、无 IO、无数据库依赖，可脱离存储独立单测。
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.domain.episodes.sync_drift import DEFAULT_TOLERANCE_NS, SyncDriftError


class CrossModalSyncStatus(StrEnum):
    ALIGNED = "ALIGNED"
    EXCEEDED = "EXCEEDED"
    UNKNOWN = "UNKNOWN"


class PairingMode(StrEnum):
    INDEX = "INDEX"
    NEAREST = "NEAREST"


@dataclass(frozen=True, slots=True)
class CrossModalErrorReport:
    """跨模态时间误差分布报告。"""

    status: CrossModalSyncStatus
    pairing_mode: PairingMode
    tolerance_ns: int
    video_count: int
    state_count: int
    paired_count: int
    min_abs_error_ns: int | None
    max_abs_error_ns: int | None
    mean_abs_error_ns: float | None
    p50_abs_error_ns: int | None
    p95_abs_error_ns: int | None
    p99_abs_error_ns: int | None
    mean_signed_error_ns: float | None
    drift_slope_ppm: float | None
    issues: tuple[str, ...]

    def to_payload(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "pairing_mode": self.pairing_mode.value,
            "tolerance_ns": self.tolerance_ns,
            "video_count": self.video_count,
            "state_count": self.state_count,
            "paired_count": self.paired_count,
            "min_abs_error_ns": self.min_abs_error_ns,
            "max_abs_error_ns": self.max_abs_error_ns,
            "mean_abs_error_ns": self.mean_abs_error_ns,
            "p50_abs_error_ns": self.p50_abs_error_ns,
            "p95_abs_error_ns": self.p95_abs_error_ns,
            "p99_abs_error_ns": self.p99_abs_error_ns,
            "mean_signed_error_ns": self.mean_signed_error_ns,
            "drift_slope_ppm": self.drift_slope_ppm,
            "issues": list(self.issues),
        }


def _validate_timestamps(values: Sequence[int], name: str) -> tuple[int, ...]:
    result: list[int] = []
    for item in values:
        if isinstance(item, bool) or not isinstance(item, int):
            raise SyncDriftError(f"{name} 中的时间戳必须是整数（纳秒）")
        result.append(item)
    return tuple(result)


def _percentile_sorted(sorted_vals: Sequence[int], pct: float) -> int:
    """确定性最近秩百分位（Nearest-Rank）。"""
    n = len(sorted_vals)
    idx = min(n - 1, max(0, int((pct / 100.0) * n + 0.999999999) - 1))
    return sorted_vals[idx]


def _estimate_drift_slope_ppm(x_ns: Sequence[int], signed_errors_ns: Sequence[int]) -> float | None:
    """用线性回归估算误差随时间的漂移斜率（ppm = 1e-6）。"""
    n = len(x_ns)
    if n < 2:
        return None
    x0 = x_ns[0]
    xs = [x - x0 for x in x_ns]
    span = max(xs) - min(xs)
    if span <= 0:
        return None
    mean_x = sum(xs) / n
    mean_y = sum(signed_errors_ns) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, signed_errors_ns, strict=True))
    den = sum((x - mean_x) ** 2 for x in xs)
    if den == 0:
        return None
    slope = num / den
    return round(slope * 1_000_000.0, 6)


def analyze_cross_modal_error(
    video_timestamps_ns: Sequence[int],
    state_timestamps_ns: Sequence[int],
    *,
    pairing_mode: PairingMode = PairingMode.INDEX,
    tolerance_ns: int = DEFAULT_TOLERANCE_NS,
) -> CrossModalErrorReport:
    """计算视频流与状态流之间的跨模态时间误差分布。"""
    if isinstance(tolerance_ns, bool) or not isinstance(tolerance_ns, int) or tolerance_ns < 0:
        raise SyncDriftError("tolerance_ns 必须是非负整数")

    video = _validate_timestamps(video_timestamps_ns, "video_timestamps_ns")
    state = _validate_timestamps(state_timestamps_ns, "state_timestamps_ns")

    if not video or not state:
        return CrossModalErrorReport(
            status=CrossModalSyncStatus.UNKNOWN,
            pairing_mode=pairing_mode,
            tolerance_ns=tolerance_ns,
            video_count=len(video),
            state_count=len(state),
            paired_count=0,
            min_abs_error_ns=None,
            max_abs_error_ns=None,
            mean_abs_error_ns=None,
            p50_abs_error_ns=None,
            p95_abs_error_ns=None,
            p99_abs_error_ns=None,
            mean_signed_error_ns=None,
            drift_slope_ppm=None,
            issues=("NO_SAMPLES",),
        )

    if pairing_mode is PairingMode.INDEX and len(video) != len(state):
        return CrossModalErrorReport(
            status=CrossModalSyncStatus.UNKNOWN,
            pairing_mode=pairing_mode,
            tolerance_ns=tolerance_ns,
            video_count=len(video),
            state_count=len(state),
            paired_count=0,
            min_abs_error_ns=None,
            max_abs_error_ns=None,
            mean_abs_error_ns=None,
            p50_abs_error_ns=None,
            p95_abs_error_ns=None,
            p99_abs_error_ns=None,
            mean_signed_error_ns=None,
            drift_slope_ppm=None,
            issues=("LENGTH_MISMATCH",),
        )

    signed_errors: list[int] = []
    if pairing_mode is PairingMode.INDEX:
        for v, s in zip(video, state, strict=True):
            signed_errors.append(v - s)
    else:
        sorted_state = sorted(state)
        n_state = len(sorted_state)
        for v in video:
            pos = bisect_left(sorted_state, v)
            if pos == 0:
                nearest = sorted_state[0]
            elif pos == n_state:
                nearest = sorted_state[-1]
            else:
                before = sorted_state[pos - 1]
                after = sorted_state[pos]
                nearest = before if (v - before) <= (after - v) else after
            signed_errors.append(v - nearest)

    abs_errors = sorted(abs(e) for e in signed_errors)
    paired_count = len(abs_errors)
    min_abs = abs_errors[0]
    max_abs = abs_errors[-1]
    mean_abs = round(sum(abs_errors) / paired_count, 3)
    mean_signed = round(sum(signed_errors) / paired_count, 3)
    p50 = _percentile_sorted(abs_errors, 50.0)
    p95 = _percentile_sorted(abs_errors, 95.0)
    p99 = _percentile_sorted(abs_errors, 99.0)
    slope_ppm = _estimate_drift_slope_ppm(video, signed_errors)

    issues: list[str] = []
    if max_abs > tolerance_ns:
        issues.append("ERROR_EXCEEDED")
        status = CrossModalSyncStatus.EXCEEDED
    else:
        status = CrossModalSyncStatus.ALIGNED

    return CrossModalErrorReport(
        status=status,
        pairing_mode=pairing_mode,
        tolerance_ns=tolerance_ns,
        video_count=len(video),
        state_count=len(state),
        paired_count=paired_count,
        min_abs_error_ns=min_abs,
        max_abs_error_ns=max_abs,
        mean_abs_error_ns=mean_abs,
        p50_abs_error_ns=p50,
        p95_abs_error_ns=p95,
        p99_abs_error_ns=p99,
        mean_signed_error_ns=mean_signed,
        drift_slope_ppm=slope_ppm,
        issues=tuple(issues),
    )


__all__ = [
    "CrossModalErrorReport",
    "CrossModalSyncStatus",
    "PairingMode",
    "analyze_cross_modal_error",
]
