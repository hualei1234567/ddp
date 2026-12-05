"""Episode 关联视频帧索引的只读 SQLAlchemy 仓储（V6.1）。

复用迁移 0087 的 ``video_frames`` 表与 ``episode_raw_assets`` 关联表：
- 所有查询强制按 ``scope.project_id`` 隔离；
- Episode 无关联原始资产或无帧索引时返回空列表与全 0 汇总，绝不造假；
- 汇总统计单次 SQL 聚合完成，不拉全表到内存也不做 N+1 查询。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.domain.annotation.errors import DomainValidationError
from app.domain.identity.models import ProjectScope
from app.infrastructure.db.models.episodes import EpisodeModel, EpisodeRawAssetModel
from app.infrastructure.db.models.video_frame import VideoFrameModel


@dataclass(frozen=True, slots=True)
class VideoFrameItem:
    """对外只读展示的一条视频帧索引记录。"""

    frame_index: int
    stream_id: str
    pts_seconds: Decimal | None
    timestamp_raw: str | None
    timestamp_normalized_seconds: Decimal | None
    normalize_method: str | None
    time_base: str | None
    is_keyframe: bool
    decode_status: str
    error_message: str | None


@dataclass(frozen=True, slots=True)
class VideoFrameSummary:
    """Episode 视频帧解码与时间归一化汇总。"""

    total_frames: int
    decoded_count: int
    failed_count: int
    normalized_count: int


@dataclass(frozen=True, slots=True)
class StreamWindowStats:
    """Episode 单路视频流在数据库中的时间窗口聚合统计。"""

    stream_id: str
    start_time_ns: int
    end_time_ns: int
    frame_count: int


@dataclass(frozen=True, slots=True)
class VideoFramePage:
    """Episode 视频帧索引分页结果。"""

    episode_id: UUID
    raw_asset_ids: tuple[UUID, ...]
    summary: VideoFrameSummary
    items: tuple[VideoFrameItem, ...]
    limit: int
    offset: int


class SqlVideoFrameRepository:
    """按 Episode 查询 ``video_frames`` 索引的只读仓储。"""

    def __init__(self, session: Session, *, max_span_frames: int | None = None) -> None:
        if max_span_frames is not None and max_span_frames <= 0:
            raise ValueError("max_span_frames 必须为正整数")
        self._session = session
        self._max_span_frames = max_span_frames

    def span_pts(
        self,
        scope: ProjectScope,
        *,
        episode_id: UUID,
        episode_version: int,
        stream_id: str,
        start_frame: int,
        end_frame: int,
    ) -> tuple[Decimal, Decimal]:
        """服务端权威帧窗口：单资产单流、连续归一化帧、明确的排他结束帧。"""
        if self._max_span_frames is None or end_frame - start_frame + 1 > self._max_span_frames:
            raise DomainValidationError("帧区间超过服务端配置的查询上限")
        episode = self._session.scalar(
            select(EpisodeModel)
            .where(
                EpisodeModel.project_id == scope.project_id,
                EpisodeModel.id == episode_id,
            )
            .with_for_update()
        )
        if episode is None or episode.episode_version != episode_version:
            raise DomainValidationError("Episode 不存在或版本已漂移")
        if episode.time_domain != "UTC":
            raise DomainValidationError("Episode 时间域不是 UTC，无法映射帧 PTS")
        assets = (
            self._session.execute(
                select(VideoFrameModel.asset_id)
                .join(
                    EpisodeRawAssetModel,
                    (EpisodeRawAssetModel.project_id == VideoFrameModel.project_id)
                    & (EpisodeRawAssetModel.asset_id == VideoFrameModel.asset_id),
                )
                .where(
                    VideoFrameModel.project_id == scope.project_id,
                    EpisodeRawAssetModel.episode_id == episode_id,
                    VideoFrameModel.stream_id == stream_id,
                    VideoFrameModel.frame_index >= start_frame,
                    VideoFrameModel.frame_index <= end_frame + 1,
                )
                .distinct()
            )
            .scalars()
            .all()
        )
        if len(assets) != 1:
            raise DomainValidationError("流帧索引缺失或来源资产不唯一")
        rows = self._session.scalars(
            select(VideoFrameModel)
            .where(
                VideoFrameModel.project_id == scope.project_id,
                VideoFrameModel.asset_id == assets[0],
                VideoFrameModel.stream_id == stream_id,
                VideoFrameModel.frame_index >= start_frame,
                VideoFrameModel.frame_index <= end_frame + 1,
            )
            .order_by(VideoFrameModel.frame_index)
        ).all()
        if len(rows) != end_frame - start_frame + 2:
            raise DomainValidationError("帧索引不连续或缺少结束帧边界")
        previous: Decimal | None = None
        for index, row in enumerate(rows, start_frame):
            pts = row.timestamp_normalized_seconds
            if (
                row.frame_index != index
                or row.decode_status != "OK"
                or pts is None
                or (previous is not None and pts <= previous)
            ):
                raise DomainValidationError("帧索引或归一化 PTS 不满足权威边界")
            previous = pts
        return rows[0].timestamp_normalized_seconds, rows[-1].timestamp_normalized_seconds

    def list_for_episode(
        self,
        scope: ProjectScope,
        episode_id: UUID,
        *,
        stream_id: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> VideoFramePage:
        asset_ids = tuple(
            self._session.scalars(
                select(EpisodeRawAssetModel.asset_id)
                .where(
                    EpisodeRawAssetModel.project_id == scope.project_id,
                    EpisodeRawAssetModel.episode_id == episode_id,
                )
                .distinct()
                .order_by(EpisodeRawAssetModel.asset_id)
            ).all()
        )
        if not asset_ids:
            return VideoFramePage(
                episode_id=episode_id,
                raw_asset_ids=(),
                summary=VideoFrameSummary(
                    total_frames=0,
                    decoded_count=0,
                    failed_count=0,
                    normalized_count=0,
                ),
                items=(),
                limit=limit,
                offset=offset,
            )

        conditions = [
            VideoFrameModel.project_id == scope.project_id,
            VideoFrameModel.asset_id.in_(asset_ids),
        ]
        if stream_id is not None:
            conditions.append(VideoFrameModel.stream_id == stream_id)

        summary_row = self._session.execute(
            select(
                func.count(VideoFrameModel.id),
                func.coalesce(
                    func.sum(case((VideoFrameModel.decode_status == "OK", 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(case((VideoFrameModel.decode_status == "DECODE_ERROR", 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (VideoFrameModel.timestamp_normalized_seconds.is_not(None), 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
            ).where(*conditions)
        ).one()

        summary = VideoFrameSummary(
            total_frames=int(summary_row[0] or 0),
            decoded_count=int(summary_row[1] or 0),
            failed_count=int(summary_row[2] or 0),
            normalized_count=int(summary_row[3] or 0),
        )

        if summary.total_frames == 0:
            return VideoFramePage(
                episode_id=episode_id,
                raw_asset_ids=asset_ids,
                summary=summary,
                items=(),
                limit=limit,
                offset=offset,
            )

        rows = self._session.scalars(
            select(VideoFrameModel)
            .where(*conditions)
            .order_by(
                VideoFrameModel.stream_id.asc(),
                VideoFrameModel.frame_index.asc(),
                VideoFrameModel.id.asc(),
            )
            .offset(offset)
            .limit(limit)
        ).all()

        items = tuple(
            VideoFrameItem(
                frame_index=row.frame_index,
                stream_id=row.stream_id,
                pts_seconds=row.pts_seconds,
                timestamp_raw=row.timestamp_raw,
                timestamp_normalized_seconds=row.timestamp_normalized_seconds,
                normalize_method=row.normalize_method,
                time_base=row.time_base,
                is_keyframe=bool(row.is_keyframe),
                decode_status=row.decode_status,
                # 迁移 0087 未落 error_message 列，严格返回 None，不编造错误文案。
                error_message=None,
            )
            for row in rows
        )
        return VideoFramePage(
            episode_id=episode_id,
            raw_asset_ids=asset_ids,
            summary=summary,
            items=items,
            limit=limit,
            offset=offset,
        )

    def aggregate_stream_windows(
        self,
        scope: ProjectScope,
        episode_id: UUID,
    ) -> list[StreamWindowStats]:
        """按 stream_id 聚合已入库 Episode 的归一化视频帧时间窗口（纳秒）。"""
        asset_ids = tuple(
            self._session.scalars(
                select(EpisodeRawAssetModel.asset_id)
                .where(
                    EpisodeRawAssetModel.project_id == scope.project_id,
                    EpisodeRawAssetModel.episode_id == episode_id,
                )
                .distinct()
                .order_by(EpisodeRawAssetModel.asset_id)
            ).all()
        )
        if not asset_ids:
            return []

        rows = self._session.execute(
            select(
                VideoFrameModel.stream_id,
                func.min(VideoFrameModel.timestamp_normalized_seconds).label("min_ts"),
                func.max(VideoFrameModel.timestamp_normalized_seconds).label("max_ts"),
                func.count(VideoFrameModel.id).label("frame_count"),
            )
            .where(
                VideoFrameModel.project_id == scope.project_id,
                VideoFrameModel.asset_id.in_(asset_ids),
                VideoFrameModel.timestamp_normalized_seconds.is_not(None),
            )
            .group_by(VideoFrameModel.stream_id)
            .order_by(VideoFrameModel.stream_id)
        ).all()

        windows: list[StreamWindowStats] = []
        for row in rows:
            if row.min_ts is None or row.max_ts is None:
                continue
            start_ns = int(Decimal(row.min_ts) * Decimal(1_000_000_000))
            end_ns = int(Decimal(row.max_ts) * Decimal(1_000_000_000))
            if end_ns <= start_ns:
                continue
            windows.append(
                StreamWindowStats(
                    stream_id=row.stream_id,
                    start_time_ns=start_ns,
                    end_time_ns=end_ns,
                    frame_count=int(row.frame_count),
                )
            )
        return windows
