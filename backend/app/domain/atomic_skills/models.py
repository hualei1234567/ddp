"""原子技能库领域模型与帧率区间匹配规则。

职责：
1. 定义 `FpsInterval`（支持上下限及开闭区间）的严格合法性校验、包含/覆盖/重叠判定；
2. 定义 `AtomicSkillExpert`（原子技能专家）与 `AtomicActionBinding`（标注关联）；
3. 提供 `match_expert_for_interval` 与 `detect_interval_overlaps` 纯函数，
   明确区间重叠的匹配与提示规则。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class AtomicSkillError(ValueError):
    """原子技能库领域校验异常。"""


class FpsMatchLevel(StrEnum):
    EXACT_COVER = "EXACT_COVER"
    PARTIAL_OVERLAP = "PARTIAL_OVERLAP"
    DISJOINT = "DISJOINT"


@dataclass(frozen=True, slots=True)
class FpsInterval:
    """适用帧率区间（单位 fps），支持上下限及开闭区间。"""

    min_fps: float
    max_fps: float
    min_inclusive: bool = True
    max_inclusive: bool = True

    def __post_init__(self) -> None:
        for name, val in (("min_fps", self.min_fps), ("max_fps", self.max_fps)):
            if isinstance(val, bool) or not isinstance(val, int | float):
                raise AtomicSkillError(f"{name} 必须是数值")
            if not math.isfinite(float(val)) or float(val) <= 0:
                raise AtomicSkillError(f"{name} 必须是大于 0 的有限数值")
        if self.min_fps > self.max_fps:
            raise AtomicSkillError("帧率下限 min_fps 不能大于上限 max_fps")
        if self.min_fps == self.max_fps and not (self.min_inclusive and self.max_inclusive):
            raise AtomicSkillError("当 min_fps == max_fps 时，必须为闭区间 [x, x]")

    def format_label(self) -> str:
        left = "[" if self.min_inclusive else "("
        right = "]" if self.max_inclusive else ")"
        return f"{left}{self.min_fps:g}, {self.max_fps:g}{right} fps"

    def contains(self, fps: float) -> bool:
        lower_ok = fps >= self.min_fps if self.min_inclusive else fps > self.min_fps
        upper_ok = fps <= self.max_fps if self.max_inclusive else fps < self.max_fps
        return lower_ok and upper_ok

    def overlaps(self, other: FpsInterval) -> bool:
        """判定两个帧率区间是否存在交集（精确处理开闭区间边界）。"""
        if self.max_fps < other.min_fps or other.max_fps < self.min_fps:
            return False
        if self.max_fps == other.min_fps:
            return self.max_inclusive and other.min_inclusive
        if other.max_fps == self.min_fps:
            return other.max_inclusive and self.min_inclusive
        return True

    def covers(self, target: FpsInterval) -> bool:
        """判定当前区间是否完全覆盖目标区间。"""
        if self.min_fps > target.min_fps:
            return False
        if self.min_fps == target.min_fps and not self.min_inclusive and target.min_inclusive:
            return False
        if self.max_fps < target.max_fps:
            return False
        if self.max_fps == target.max_fps and not self.max_inclusive and target.max_inclusive:
            return False
        return True


def match_expert_for_interval(
    expert_interval: FpsInterval, target_interval: FpsInterval
) -> tuple[FpsMatchLevel, str | None]:
    """评估专家适用帧率区间与标注目标帧率区间的匹配级别与提示。"""
    if expert_interval.covers(target_interval):
        return FpsMatchLevel.EXACT_COVER, None
    if expert_interval.overlaps(target_interval):
        return (
            FpsMatchLevel.PARTIAL_OVERLAP,
            f"目标帧率区间 {target_interval.format_label()} 与专家适用区间 "
            f"{expert_interval.format_label()} 仅部分重叠，请确认边界帧率适配性",
        )
    return (
        FpsMatchLevel.DISJOINT,
        f"目标帧率区间 {target_interval.format_label()} 与专家适用区间 "
        f"{expert_interval.format_label()} 无交集",
    )


@dataclass(frozen=True, slots=True)
class IntervalOverlapWarning:
    """同一标注对象上两个原子动作的帧率区间重叠提示。"""

    binding_a_id: UUID
    action_a_id: str
    binding_b_id: UUID
    action_b_id: str
    message: str


def detect_interval_overlaps(
    items: Sequence[tuple[UUID, str, FpsInterval]],
) -> list[IntervalOverlapWarning]:
    """检测同一标注对象上多个帧率区间标注之间的重叠情况。"""
    warnings: list[IntervalOverlapWarning] = []
    n = len(items)
    for i in range(n):
        id_a, act_a, iv_a = items[i]
        for j in range(i + 1, n):
            id_b, act_b, iv_b = items[j]
            if iv_a.overlaps(iv_b):
                warnings.append(
                    IntervalOverlapWarning(
                        binding_a_id=id_a,
                        action_a_id=act_a,
                        binding_b_id=id_b,
                        action_b_id=act_b,
                        message=(
                            f"原子动作 {act_a} ({iv_a.format_label()}) 与 "
                            f"{act_b} ({iv_b.format_label()}) 帧率区间存在重叠"
                        ),
                    )
                )
    return warnings


@dataclass(frozen=True, slots=True)
class AtomicSkillExpert:
    """原子技能专家领域实体。"""

    skill_id: UUID
    project_id: UUID
    action_id: str
    name: str
    description: str
    fps_interval: FpsInterval
    expert_key: str
    version: int
    enabled: bool
    extension_config: dict[str, object]
    created_at: datetime
    updated_at: datetime
    created_by: UUID
    updated_by: UUID


__all__ = [
    "AtomicSkillError",
    "AtomicSkillExpert",
    "FpsInterval",
    "FpsMatchLevel",
    "IntervalOverlapWarning",
    "detect_interval_overlaps",
    "match_expert_for_interval",
]
