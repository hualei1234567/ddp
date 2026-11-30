"""LLM-as-Judge 校准与漂移的只读 HTTP 路由（V61-017）。

## 为什么需要这一层

``domain/annotation/judge_calibration.py`` 的准确率 / Cohen's kappa / 漂移
判定早已实现并有 14 项单测，但**没有任何 API 消费方**——「judge 还准不准」
只能靠跑脚本。这正是本项目反复出现的「能力空转」形态（见 MEM-INC-027 同类
风险）：代码存在、测试全绿，但线上没有任何路径能触发它。

## 为什么是纯计算端点

与 ``prm-trajectory-annotations/{id}/fork`` 的预览语义一致：调用方传入
配对样本，服务端返回报告，**不落库、不缓存**。理由是校准集的权威事实
（哪条是黄金样本、人工 ground truth 是什么）属于标注域已有的表，
本端点只做「给定配对 → 返回指标」的纯函数计算，避免再造一套存储。

## 权限

读权限（项目成员）。校准报告只含聚合指标，不含任何标注内容本身；
跨项目由 ``scope`` 强制隔离。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.annotation_common import ReadScope
from app.domain.annotation.judge_calibration import (
    DEFAULT_MAX_KAPPA_DROP,
    DEFAULT_MIN_SAMPLES,
    CalibrationSample,
    detect_drift,
    evaluate_calibration,
)
from app.domain.annotation.judge_routing import SwapVerdict

router = APIRouter(prefix="/projects/{project_id}", tags=["annotation-quality"])

_VERDICT_PATTERN = "^(A|B|TIE)$"


class CalibrationSampleIn(BaseModel):
    """一条配对样本：judge 判决 + 人工 ground truth。"""

    model_config = ConfigDict(extra="forbid")

    judge_verdict: str = Field(pattern=_VERDICT_PATTERN, description="judge 判决：A / B / TIE")
    human_verdict: str = Field(pattern=_VERDICT_PATTERN, description="人工 ground truth")
    comparable: bool = Field(
        default=True,
        description=(
            "人工标注是否与 judge 判决可比；false 表示人工未标/维度不同，"
            "**不计入**准确率分母（混进去会让「没判」看起来像「判错」）"
        ),
    )

    def to_domain(self) -> CalibrationSample:
        return CalibrationSample(
            judge_verdict=SwapVerdict(self.judge_verdict),
            human_verdict=SwapVerdict(self.human_verdict),
            comparable=self.comparable,
        )


class CalibrationReportOut(BaseModel):
    """单个校准集的一致性报告。"""

    total_samples: int = Field(ge=0, description="样本总数（含不可比）")
    comparable_samples: int = Field(ge=0, description="计入分母的可比样本数")
    correct: int = Field(ge=0, description="judge 与人工一致的条数")
    accuracy: float | None = Field(
        default=None,
        description="correct / comparable；null 表示没有可比样本（不是 0 分）",
    )
    kappa: float | None = Field(
        default=None,
        description=(
            "3 类 Cohen's kappa；null 表示类别分布退化（数学上 0/0），" "不是「完全一致」"
        ),
    )
    judge_distribution: dict[str, int] = Field(description="judge 判决分布（按类别排序）")
    human_distribution: dict[str, int] = Field(description="人工判决分布（按类别排序）")
    is_degenerate: bool = Field(
        description="judge 只输出单一类别——此时准确率可能很高但 kappa 无意义"
    )


class DriftReportOut(BaseModel):
    """两个时间窗的一致性漂移结论。"""

    verdict: str = Field(description="STABLE / DRIFTED / IMPROVED / INSUFFICIENT_DATA")
    baseline: CalibrationReportOut = Field(description="基线窗口报告")
    current: CalibrationReportOut = Field(description="当前窗口报告")
    kappa_delta: float | None = Field(default=None, description="current.kappa - baseline.kappa")
    accuracy_delta: float | None = Field(
        default=None, description="current.accuracy - baseline.accuracy"
    )
    max_kappa_drop: float = Field(description="判定漂移的 kappa 下降阈值")
    min_samples: int = Field(description="下结论所需的最小可比样本数")
    reasons: list[str] = Field(description="结论依据（人类可读，逐条说明为何这样判）")


def _report_out(report: object) -> CalibrationReportOut:
    payload = report.to_payload()  # type: ignore[attr-defined]
    return CalibrationReportOut(
        total_samples=int(payload["total_samples"]),  # type: ignore[arg-type]
        comparable_samples=int(payload["comparable_samples"]),  # type: ignore[arg-type]
        correct=int(payload["correct"]),  # type: ignore[arg-type]
        accuracy=payload["accuracy"],  # type: ignore[arg-type]
        kappa=payload["kappa"],  # type: ignore[arg-type]
        judge_distribution=dict(payload["judge_distribution"]),  # type: ignore[arg-type]
        human_distribution=dict(payload["human_distribution"]),  # type: ignore[arg-type]
        is_degenerate=bool(payload["is_degenerate"]),
    )


@router.post(
    "/annotation-judge-calibration/report",
    response_model=CalibrationReportOut,
    summary="LLM-as-Judge 校准集一致性报告（纯计算，不落库）",
)
def evaluate_judge_calibration(
    payload: list[CalibrationSampleIn],
    scope: ReadScope,
) -> CalibrationReportOut:
    """给定配对样本，返回准确率与 Cohen's kappa。

    **为什么是 POST 而不是 GET**：样本列表可能很长，塞进查询串会撞 URL 长度
    上限；语义上它仍是只读纯计算（无副作用、幂等），与 PRM fork 预览同构。

    三条语义必须照实渲染（与领域层一致）：

    1. ``accuracy`` 为 ``null`` ≠ 0 分：没有可比样本时不下结论；
    2. ``kappa`` 为 ``null`` ≠ 1.0：judge 只输出单一类别时 kappa 数学上是 0/0；
    3. 单方 ``TIE`` 算错，只有双方都是 ``TIE`` 才算对（保守口径）。
    """
    samples = [item.to_domain() for item in payload]
    return _report_out(evaluate_calibration(samples))


@router.post(
    "/annotation-judge-calibration/drift",
    response_model=DriftReportOut,
    summary="LLM-as-Judge 跨时间窗漂移判定（纯计算，不落库）",
)
def detect_judge_drift(
    baseline: list[CalibrationSampleIn],
    current: list[CalibrationSampleIn],
    scope: ReadScope,
    max_kappa_drop: Annotated[float, Query(ge=0, le=1)] = DEFAULT_MAX_KAPPA_DROP,
    min_samples: Annotated[int, Query(ge=1, le=10000)] = DEFAULT_MIN_SAMPLES,
) -> DriftReportOut:
    """比较两个时间窗的一致性，判定 ``STABLE`` / ``DRIFTED`` / ``IMPROVED``。

    样本不足时返回 ``INSUFFICIENT_DATA`` 并**照实给出**已算出的指标——不下
    结论不等于没有数据，把两者混为一谈会让「刚上线样本少」看起来像「质量稳定」。
    """
    report = detect_drift(
        [item.to_domain() for item in baseline],
        [item.to_domain() for item in current],
        max_kappa_drop=max_kappa_drop,
        min_samples=min_samples,
    )
    payload = report.to_payload()
    return DriftReportOut(
        verdict=str(payload["verdict"]),
        baseline=_report_out(report.baseline),
        current=_report_out(report.current),
        kappa_delta=payload["kappa_delta"],  # type: ignore[arg-type]
        accuracy_delta=payload["accuracy_delta"],  # type: ignore[arg-type]
        max_kappa_drop=float(payload["max_kappa_drop"]),  # type: ignore[arg-type]
        min_samples=int(payload["min_samples"]),  # type: ignore[arg-type]
        reasons=[str(item) for item in payload["reasons"]],  # type: ignore[union-attr]
    )
