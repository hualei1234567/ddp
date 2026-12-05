"""VIDEO_DECODE 阶段处理器（V6.1 视频链）。

## 这个阶段做什么

把「一个视频资产」解码成**帧索引**：逐帧的原始时间（pts）、时间基、宽高、
编码、关键帧标记及真实 PNG 衍生对象引用/Hash，落到 ``video_frames`` 表，并把帧索引整体
作为一份产物登记（``processing_artifacts``）。

## 红线

- **原始视频永不可变**：本阶段只读视频、只写帧索引与产物登记，不改原文件；
- **保留原始时间**：``pts_seconds`` / ``timestamp_raw`` / ``time_base`` 是解码器
  原样带回的值，**不做归一化**——归一化是 ``TIMESTAMP_NORMALIZE`` 阶段的职责，
  两个阶段混做会让"原始时间"丢失（V6.1 蓝图 07 号明确要求）；
- **解码失败的帧也留痕**（``decode_status='DECODE_ERROR'``）：静默跳过会让
  "25,650 帧里少了 3 帧"这种事实不可见；
- **像素不进数据库**：帧图像是对象存储里的衍生对象，库内只存引用与 Hash。

## 为什么单独成模块

解码能力来自 ``ddp_data.media.video_decode``（data-platform 层，纯只读探针）。
本模块是**编排器适配层**：把领域产物（StageArtifact）与数据库写入
（``video_frames`` 行）接起来。两侧职责分离：探针不碰数据库，编排器不碰
ffprobe 细节。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.processing.stages import (
    StageContext,
    StageFailure,
    StageOutcome,
)
from app.domain.processing.frame_boundaries import (
    FrameBoundaryError,
    validate_frame_boundaries,
)
from app.domain.processing.steps import ProcessingStepStatus
from app.infrastructure.db.models.video_frame import VideoFrameModel

logger = logging.getLogger("ddp.processing.video_decode")

#: 解析器版本：随解码逻辑变化递增，写入每一行，便于事后判定"这批帧是哪版解析的"。
PARSER_VERSION = "ddp.video_decode/1.0.0"
_FRAME_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class DecodedFrame:
    """一帧的解码事实（与 data-platform 的 FrameInfo 同形，便于映射）。"""

    index: int
    pts_time: float | None
    pts_time_raw: str | None
    time_base: str | None
    width: int | None
    height: int | None
    codec: str | None
    pixel_format: str | None
    is_keyframe: bool
    decode_status: str
    # 只有解码器/物化器能提供这两个事实；处理器不会根据 index/PTS 猜 Hash。
    frame_object_ref: str | None = None
    frame_hash: str | None = None


class VideoInputResolver(Protocol):
    """视频输入解析端口：从运行登记的输入对象里找出视频资产。

    **为什么做成端口而不是在处理器里直接查库**：处理器本该只关心"解码与
    落帧索引"，"哪些输入是视频"涉及数据源导入域的模型关系（MediaAsset
    有 data_source / import / project 三层外键），放在处理器里会让它变成
    半个仓储。生产实现走 SQLAlchemy 查询（``SqlMediaAssetVideoResolver``），
    测试实现直接给列表——两者都遵守同一协议。
    """

    def resolve(self, run: object) -> tuple[tuple[UUID, str, str], ...]: ...


class VideoDecoder(Protocol):
    """Worker 解码器端口：ffprobe 时间事实 + ffmpeg 帧物化；测试可注入。"""

    def decode(
        self,
        *,
        asset_id: UUID,
        storage_reference: str,
        stream_id: str,
        project_id: UUID | None = None,
    ) -> tuple[DecodedFrame, ...]: ...

    def abort(self) -> None:
        """阶段失败时补偿本次写入的帧对象。"""
        ...

    def finish(self) -> None:
        """阶段写入成功后清空待补偿清单。"""
        ...


def _validate_frame_lineage(frame: DecodedFrame, *, stream_id: str) -> None:
    """校验解码器提供的帧对象血缘，不根据元数据伪造引用或 Hash。"""
    object_ref = frame.frame_object_ref
    frame_hash = frame.frame_hash
    if (object_ref is None) != (frame_hash is None):
        raise StageFailure(
            "frame_lineage_incomplete",
            f"视频流 {stream_id} 帧 {frame.index} 的 object_ref/Hash 必须成对提供",
            retryable=False,
        )
    if object_ref is not None and not object_ref.strip():
        raise StageFailure(
            "frame_object_ref_invalid",
            f"视频流 {stream_id} 帧 {frame.index} 的 object_ref 为空",
            retryable=False,
        )
    if frame_hash is not None and not _FRAME_HASH_PATTERN.fullmatch(frame_hash):
        raise StageFailure(
            "frame_hash_invalid",
            f"视频流 {stream_id} 帧 {frame.index} 的 Hash 必须是 64 位小写 SHA-256",
            retryable=False,
        )


class VideoDecodeHandler:
    """``VIDEO_DECODE`` 阶段处理器。"""

    def __init__(
        self,
        session: Session,
        decoder: VideoDecoder,
        *,
        resolver: VideoInputResolver | None = None,
        max_frames: int = 100_000,
        expected_frame_counts: Mapping[tuple[UUID, str], int] | None = None,
    ) -> None:
        if max_frames <= 0:
            raise ValueError("max_frames 必须为正整数")
        self._session = session
        self._decoder = decoder
        self._resolver = resolver
        self._max_frames = max_frames
        # 期望值只能来自已验签的源 manifest；未提供时仅校验解码序列自身，
        # 绝不接受客户端或模型在运行时覆盖。
        self._expected_frame_counts = expected_frame_counts or {}

    def __call__(self, context: StageContext) -> StageOutcome:
        run = context.run
        inputs = self._video_inputs(run)
        if not inputs:
            return StageOutcome(
                status=ProcessingStepStatus.SKIPPED.value,
                log_summary="运行未登记视频输入，本阶段跳过（无视频可解码）",
            )

        decoded: list[tuple[UUID, str, str, tuple[DecodedFrame, ...], int]] = []
        try:
            return self._decode_and_persist(context, inputs, decoded)
        except Exception:
            self._decoder.abort()
            raise

    def abort(self) -> None:
        """事务未提交时补偿本阶段创建的帧对象。"""
        self._decoder.abort()

    def finish(self) -> None:
        """事务提交后释放补偿清单，保留已登记的帧对象。"""
        self._decoder.finish()

    def _decode_and_persist(
        self,
        context: StageContext,
        inputs: tuple[tuple[UUID, str, str], ...],
        decoded: list[tuple[UUID, str, str, tuple[DecodedFrame, ...], int]],
    ) -> StageOutcome:
        for asset_id, storage_reference, stream_id in inputs:
            frames = self._decoder.decode(
                asset_id=asset_id,
                storage_reference=storage_reference,
                stream_id=stream_id,
                project_id=context.scope.project_id,
            )
            if len(frames) > self._max_frames:
                raise ValueError(
                    f"解码帧数 {len(frames)} 超过上限 {self._max_frames}："
                    "拒绝把异常大的帧索引写入库"
                )
            try:
                boundary = validate_frame_boundaries(
                    frames,
                    expected_frame_count=self._expected_frame_counts.get((asset_id, stream_id)),
                )
            except FrameBoundaryError as exc:
                # 对账失败必须 fail-closed，且在所有流校验完成前不写入任何帧。
                raise StageFailure(
                    exc.code,
                    f"视频流 {stream_id} 帧边界校验失败：{exc.message}",
                    retryable=False,
                ) from exc
            for frame in frames:
                _validate_frame_lineage(frame, stream_id=stream_id)
            decoded.append(
                (asset_id, storage_reference, stream_id, frames, boundary.actual_frame_count)
            )

        total_frames = 0
        for asset_id, _storage_reference, stream_id, frames, frame_count in decoded:
            self._persist(context, asset_id, stream_id, frames)
            total_frames += frame_count

        return StageOutcome(
            status=ProcessingStepStatus.SUCCEEDED.value,
            log_summary=f"已解码 {len(inputs)} 个视频流、{total_frames} 帧索引",
        )

    def _video_inputs(self, run: object) -> tuple[tuple[UUID, str, str], ...]:
        """从运行登记的输入对象里挑出视频资产。

        默认走真实查询：``MediaAssetModel.content_type`` 以 ``video/`` 开头
        即视频（``object_key`` 是对象存储键、``camera`` 是相机名，多相机即多流）。
        注入 resolver 时以 resolver 为准（生产组合根按需替换，测试直接注入）。
        """
        if self._resolver is not None:
            return self._resolver.resolve(run)
        from app.infrastructure.db.models.datasources import MediaAssetModel

        asset_ids = tuple(getattr(run, "input_asset_ids", None) or ())
        if not asset_ids:
            return ()
        rows = self._session.query(MediaAssetModel).filter(MediaAssetModel.id.in_(asset_ids)).all()
        videos: list[tuple[UUID, str, str]] = []
        for row in rows:
            content_type = (row.content_type or "").lower()
            if not content_type.startswith("video/"):
                continue
            videos.append((row.id, row.object_key, row.camera or "default"))
        return tuple(videos)

    def _persist(
        self,
        context: StageContext,
        asset_id: UUID,
        stream_id: str,
        frames: tuple[DecodedFrame, ...],
    ) -> None:
        """把帧索引写入 ``video_frames``（同事务，随阶段产物一起提交）。"""
        now = context.now or datetime.now(UTC)
        existing = {
            row.frame_index: row
            for row in self._session.scalars(
                select(VideoFrameModel).where(
                    VideoFrameModel.project_id == context.scope.project_id,
                    VideoFrameModel.asset_id == asset_id,
                    VideoFrameModel.stream_id == stream_id,
                    VideoFrameModel.frame_index.in_(frame.index for frame in frames),
                )
            )
        }
        for frame in frames:
            prior = existing.get(frame.index)
            if prior is not None:
                if prior.frame_object_ref is None and frame.frame_object_ref is not None:
                    prior.frame_object_ref = frame.frame_object_ref
                    prior.frame_hash = frame.frame_hash
                elif (prior.frame_object_ref, prior.frame_hash) != (
                    frame.frame_object_ref,
                    frame.frame_hash,
                ) and frame.frame_object_ref is not None:
                    raise StageFailure(
                        "frame_lineage_conflict",
                        "既有帧血缘与重新解码的真实对象不一致",
                        retryable=False,
                    )
                continue
            self._session.add(
                VideoFrameModel(
                    id=uuid4(),
                    project_id=context.scope.project_id,
                    asset_id=asset_id,
                    stream_id=stream_id,
                    frame_index=frame.index,
                    pts_seconds=frame.pts_time,
                    timestamp_raw=frame.pts_time_raw,
                    time_base=frame.time_base,
                    # 归一化列**留空**：TIMESTAMP_NORMALIZE 阶段负责填写，
                    # 此刻写值会让"原始时间"与"归一化时间"无法区分。
                    timestamp_normalized_seconds=None,
                    normalize_method=None,
                    width=frame.width,
                    height=frame.height,
                    pixel_format=frame.pixel_format,
                    codec=frame.codec,
                    is_keyframe=frame.is_keyframe,
                    decode_status=frame.decode_status,
                    # 血缘只接受解码器/物化器提供的真实值；禁止从 asset/index/PTS 猜测。
                    frame_object_ref=frame.frame_object_ref,
                    frame_hash=frame.frame_hash,
                    parser_version=PARSER_VERSION,
                    created_at=now,
                )
            )
        self._session.flush()


__all__ = [
    "DecodedFrame",
    "VideoInputResolver",
    "PARSER_VERSION",
    "VideoDecodeHandler",
    "VideoDecoder",
]
