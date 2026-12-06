"""多流时间同步增强分析只读 HTTP 路由（V61-007）。

## 为什么需要这一层

``domain/episodes/sync_analysis.py``（增强同步分析）与 ``sync_drift.py``
提供了多路媒体/状态流时间窗口、时钟域一致性、精确帧率推导（有理数）与
漂移判定的确定性算法，并有完整单测。但此前**没有任何对外只读 API**
供前端或消费方传入多流时间声明获取分析报告与建议裁剪量。

## 纯计算端点

与 ``/annotation-judge-calibration/report`` 及 PRM fork 预览同构：
客户端 POST 提供多流时间窗口（StreamWindow）与可选同步配置（StreamSyncProfile），
服务端纯内存调用领域分析 ``analyze_stream_sync`` 返回结构化报告。
**不落库、无副作用、确定性计算**。

## 权限与项目隔离

读权限（项目成员）。跨项目由 ``scope`` 依赖强制隔离。
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_project_scope
from app.core.errors import ValidationFailedError
from app.domain.episodes.cross_modal_sync import (
    PairingMode,
    analyze_cross_modal_error,
)
from app.domain.episodes.sync_analysis import (
    FrameRate,
    StreamSyncProfile,
    analyze_stream_sync,
)
from app.domain.episodes.sync_drift import (
    DEFAULT_TOLERANCE_NS,
    StreamWindow,
    SyncDriftError,
)
from app.domain.identity.models import ProjectScope
from app.infrastructure.db.session import get_session
from app.infrastructure.repositories.video_frames import SqlVideoFrameRepository

router = APIRouter(prefix="/projects/{project_id}", tags=["episodes"])

ReadScope = Annotated[ProjectScope, Depends(get_project_scope)]


class FrameRateIn(BaseModel):
    """精确帧率输入（分子/分母均为正整数）。"""

    model_config = ConfigDict(extra="forbid")

    num: int = Field(gt=0, description="帧率分子（正整数）")
    den: int = Field(gt=0, description="帧率分母（正整数）")


class StreamSyncProfileIn(BaseModel):
    """单路流的可选同步声明与时钟信息。"""

    model_config = ConfigDict(extra="forbid")

    frame_rate: FrameRateIn | None = Field(default=None, description="精确帧率声明")
    declared_frame_count: int | None = Field(
        default=None, ge=0, description="声明的帧数（非负整数）"
    )
    clock_source: str | None = Field(default=None, description="时钟源（PTP/NTP/ROS_CLOCK 等）")
    time_domain: str | None = Field(default=None, description="时间域（UTC/ROS/DEVICE 等）")
    clock_id: str | None = Field(default=None, max_length=200, description="时钟硬件/逻辑标识")
    drift_ppm: float | None = Field(default=None, description="时钟漂移率（ppm，有限浮点数）")


class StreamWindowIn(BaseModel):
    """单路媒体/状态流的时间区间输入。"""

    model_config = ConfigDict(extra="forbid")

    stream_id: str = Field(min_length=1, max_length=128, description="机位或流轨道标识")
    start_time_ns: int = Field(description="流起始时间戳（纳秒）")
    end_time_ns: int = Field(description="流结束时间戳（纳秒，必须大于起始时间戳）")
    profile: StreamSyncProfileIn | None = Field(default=None, description="流的可选时钟与帧率配置")


class StreamSyncAnalysisRequest(BaseModel):
    """多流时间同步分析请求体。"""

    model_config = ConfigDict(extra="forbid")

    streams: list[StreamWindowIn] = Field(min_length=1, description="待分析的多流时间窗口列表")


class FrameRateOut(BaseModel):
    """精确帧率输出。"""

    model_config = ConfigDict(extra="forbid")

    num: int = Field(description="分子")
    den: int = Field(description="分母")


class StartOffsetFramesOut(BaseModel):
    """起始偏移换算的精确帧数（有理数）。"""

    model_config = ConfigDict(extra="forbid")

    numerator: int = Field(description="分子")
    denominator: int = Field(description="分母")


class CorrectionProposalOut(BaseModel):
    """只读校正建议（从未应用到原始数据）。"""

    model_config = ConfigDict(extra="forbid")

    trim_start_ns: int = Field(description="建议头部裁剪量（纳秒）")
    tail_trim_ns: int = Field(description="建议尾部裁剪量（纳秒）")
    tail_pad_ns: int = Field(description="建议尾部补齐量（纳秒）")
    trim_start_frames: int | None = Field(
        default=None, description="建议头部裁剪帧数（整帧向下取整）"
    )
    frame_aligned: bool = Field(description="偏移是否刚好落在整数帧边界上")
    applied: bool = Field(description="是否已应用（恒为 false）")


class StreamDriftOut(BaseModel):
    """单路流基础漂移信息。"""

    model_config = ConfigDict(extra="forbid")

    stream_id: str = Field(description="流标识")
    start_offset_ns: int = Field(description="相对基准流的起始偏移（纳秒）")
    duration_delta_ns: int = Field(description="相对基准流的时长差值（纳秒）")


class SyncDriftReportOut(BaseModel):
    """既有基础同步漂移报告。"""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(description="ALIGNED / EXCEEDED / UNKNOWN / SINGLE_STREAM")
    tolerance_ns: int = Field(description="判定容忍阈值（纳秒）")
    reference_stream_id: str | None = Field(default=None, description="基准流标识")
    max_start_offset_ns: int | None = Field(default=None, description="最大起始偏移（纳秒）")
    max_duration_delta_ns: int | None = Field(default=None, description="最大时长差值（纳秒）")
    streams: list[StreamDriftOut] = Field(description="各流基础漂移列表")
    issues: list[str] = Field(description="基础问题码列表")


class StreamSyncDetailOut(BaseModel):
    """单路流增强同步详情。"""

    model_config = ConfigDict(extra="forbid")

    stream_id: str = Field(description="流标识")
    start_offset_ns: int = Field(description="相对基准流起始偏移（纳秒）")
    duration_delta_ns: int = Field(description="相对基准流时长差值（纳秒）")
    clock_source: str | None = Field(default=None, description="时钟源")
    time_domain: str | None = Field(default=None, description="时间域")
    clock_id: str | None = Field(default=None, description="时钟标识")
    drift_ppm: float | None = Field(default=None, description="时钟漂移率（ppm）")
    relative_drift_ns: int | None = Field(default=None, description="窗口末端相对漂移量（纳秒）")
    frame_rate: FrameRateOut | None = Field(default=None, description="精确帧率")
    frame_count_derived: int | None = Field(default=None, description="按帧率推导的帧数")
    frame_count_declared: int | None = Field(default=None, description="声明的帧数")
    start_offset_frames: StartOffsetFramesOut | None = Field(
        default=None, description="起始偏移对应的帧位置（有理数）"
    )
    correction: CorrectionProposalOut | None = Field(default=None, description="建议校正量")
    issues: list[str] = Field(description="该流的问题码列表")


class StreamSyncAnalysisOut(BaseModel):
    """增强多流时间同步分析报告。"""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(description="整体同步状态：ALIGNED / EXCEEDED / UNKNOWN / SINGLE_STREAM")
    clock_domain_status: str = Field(description="时钟域状态：CONSISTENT / MIXED / UNKNOWN")
    frame_index_status: str = Field(
        description="帧索引状态：DERIVED / INCONSISTENT / OUT_OF_RANGE / UNKNOWN"
    )
    drift_status: str = Field(description="漂移状态：CONSISTENT / EXCEEDED / UNSTABLE / UNKNOWN")
    tolerance_ns: int = Field(description="容忍阈值（纳秒）")
    reference_stream_id: str | None = Field(default=None, description="基准流标识")
    correction_available: bool = Field(description="是否可生成校正建议")
    correction_unavailable_reason: str | None = Field(
        default=None, description="不可生成校正建议的原因码"
    )
    issues: list[str] = Field(description="整体问题码列表")
    base: SyncDriftReportOut = Field(description="既有基础漂移报告")
    streams: list[StreamSyncDetailOut] = Field(description="各流增强同步明细")


@router.post(
    "/episodes/time-sync-analysis",
    response_model=StreamSyncAnalysisOut,
    summary="多流时间同步增强分析（纯计算，不落库）",
)
def evaluate_episode_time_sync(
    payload: StreamSyncAnalysisRequest,
    scope: ReadScope,
    tolerance_ns: Annotated[int, Query(ge=0, le=10_000_000_000)] = DEFAULT_TOLERANCE_NS,
) -> StreamSyncAnalysisOut:
    """分析多流时间窗口、时钟域一致性、精确帧率推导与漂移。

    返回增强同步报告，包含各流偏移、建议裁剪量（从未应用）与状态码。
    不落库、无副作用、确定性计算。
    """
    windows: list[StreamWindow] = []
    profiles: dict[str, StreamSyncProfile] = {}

    for item in payload.streams:
        try:
            window = StreamWindow(
                stream_id=item.stream_id,
                start_time_ns=item.start_time_ns,
                end_time_ns=item.end_time_ns,
            )
        except SyncDriftError as exc:
            raise ValidationFailedError(str(exc)) from exc
        windows.append(window)

        if item.profile is not None:
            prof = item.profile
            rate: FrameRate | None = None
            if prof.frame_rate is not None:
                try:
                    rate = FrameRate(num=prof.frame_rate.num, den=prof.frame_rate.den)
                except SyncDriftError as exc:
                    raise ValidationFailedError(str(exc)) from exc

            try:
                profile = StreamSyncProfile(
                    frame_rate=rate,
                    declared_frame_count=prof.declared_frame_count,
                    clock_source=prof.clock_source,
                    time_domain=prof.time_domain,
                    clock_id=prof.clock_id,
                    drift_ppm=prof.drift_ppm,
                )
            except SyncDriftError as exc:
                raise ValidationFailedError(str(exc)) from exc
            profiles[item.stream_id] = profile

    try:
        report = analyze_stream_sync(windows, profiles, tolerance_ns=tolerance_ns)
    except SyncDriftError as exc:
        raise ValidationFailedError(str(exc)) from exc

    return StreamSyncAnalysisOut.model_validate(report.to_payload())


@router.get(
    "/episodes/{episode_id}/time-sync-report",
    response_model=StreamSyncAnalysisOut,
    summary="已入库 Episode 多流时间同步自动聚合分析（只读）",
)
def get_episode_time_sync_report(
    episode_id: UUID,
    scope: ReadScope,
    session: Annotated[Session, Depends(get_session)],
    tolerance_ns: Annotated[int, Query(ge=0, le=10_000_000_000)] = DEFAULT_TOLERANCE_NS,
) -> StreamSyncAnalysisOut:
    """自动聚合已入库 Episode 的多路归一化视频帧时间窗口，返回同步误差分布报告。"""
    repo = SqlVideoFrameRepository(session)
    stats = repo.aggregate_stream_windows(scope, episode_id)
    if not stats:
        raise ValidationFailedError(
            "该 Episode 暂无足够的可分析时间流（需至少 1 路含 2 个及以上已归一化时间戳的帧流）"
        )

    windows: list[StreamWindow] = []
    profiles: dict[str, StreamSyncProfile] = {}
    for item in stats:
        try:
            windows.append(
                StreamWindow(
                    stream_id=item.stream_id,
                    start_time_ns=item.start_time_ns,
                    end_time_ns=item.end_time_ns,
                )
            )
            profiles[item.stream_id] = StreamSyncProfile(
                declared_frame_count=item.frame_count,
            )
        except SyncDriftError as exc:
            raise ValidationFailedError(str(exc)) from exc

    try:
        report = analyze_stream_sync(windows, profiles, tolerance_ns=tolerance_ns)
    except SyncDriftError as exc:
        raise ValidationFailedError(str(exc)) from exc

    return StreamSyncAnalysisOut.model_validate(report.to_payload())


class CrossModalErrorRequest(BaseModel):
    """跨模态时间误差分布请求体。"""

    model_config = ConfigDict(extra="forbid")

    video_timestamps_ns: list[int] = Field(description="视频帧 PTS 时间戳序列（纳秒）")
    state_timestamps_ns: list[int] = Field(description="状态/动作流时间戳序列（纳秒）")
    pairing_mode: Literal["INDEX", "NEAREST"] = Field(
        default="INDEX",
        description="配对模式：INDEX（逐索引等长配对）或 NEAREST（最近邻二分匹配）",
    )


class CrossModalErrorReportOut(BaseModel):
    """跨模态时间误差分布报告。"""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(description="ALIGNED / EXCEEDED / UNKNOWN")
    pairing_mode: str = Field(description="INDEX / NEAREST")
    tolerance_ns: int = Field(description="容忍阈值（纳秒）")
    video_count: int = Field(description="视频帧数量")
    state_count: int = Field(description="状态帧数量")
    paired_count: int = Field(description="成功配对样本数")
    min_abs_error_ns: int | None = Field(description="最小绝对误差（纳秒）")
    max_abs_error_ns: int | None = Field(description="最大绝对误差（纳秒）")
    mean_abs_error_ns: float | None = Field(description="平均绝对误差（纳秒）")
    p50_abs_error_ns: int | None = Field(description="P50 绝对误差（纳秒）")
    p95_abs_error_ns: int | None = Field(description="P95 绝对误差（纳秒）")
    p99_abs_error_ns: int | None = Field(description="P99 绝对误差（纳秒）")
    mean_signed_error_ns: float | None = Field(description="有符号平均偏移（纳秒）")
    drift_slope_ppm: float | None = Field(description="误差随时间的漂移斜率（ppm）")
    issues: list[str] = Field(description="问题码列表")


@router.post(
    "/episodes/cross-modal-sync-error",
    response_model=CrossModalErrorReportOut,
    summary="跨模态时间误差分布分析（纯计算，不落库）",
)
def evaluate_cross_modal_sync_error(
    payload: CrossModalErrorRequest,
    scope: ReadScope,
    tolerance_ns: Annotated[int, Query(ge=0, le=10_000_000_000)] = DEFAULT_TOLERANCE_NS,
) -> CrossModalErrorReportOut:
    """计算视频 PTS 与状态流时间戳之间的跨模态误差分布（P50/P95/P99/均值/漂移斜率）。"""
    try:
        report = analyze_cross_modal_error(
            payload.video_timestamps_ns,
            payload.state_timestamps_ns,
            pairing_mode=PairingMode(payload.pairing_mode),
            tolerance_ns=tolerance_ns,
        )
    except SyncDriftError as exc:
        raise ValidationFailedError(str(exc)) from exc
    return CrossModalErrorReportOut.model_validate(report.to_payload())
