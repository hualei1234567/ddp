"""视频解码与输入解析的生产适配器（V6.1 视频链 T1-04 接线）。

## 职责

把两侧能力接起来，每侧只做自己擅长的事：

- 帧时间事实来自 ``ddp_data.media.video_decode.probe_frames``（只读 ffprobe）；
- 帧像素由 ffmpeg 在 Worker 临时目录逐帧物化并回读对象存储核验；
- 原始视频字节来自 ``InputObjectReader``（有界流式下载）。

本模块是**唯一的拼接点**：探针不碰对象存储，读取器不碰 ffprobe，
应用层处理器只依赖 ``VideoDecoder`` / ``VideoInputResolver`` 两个端口。

## 红线

- **原始视频永不可变**：只下载到 Worker 临时目录，解码后即删，
  绝不回写原对象；
- **有界**：下载、帧数、单帧字节、子进程超时与视频物化预算分别受配置约束；
- **不静默降级**：ffprobe 缺失、超时、输出超限一律抛
  ``StageFailure``（由处理器翻译为阶段失败），不返回空帧列表冒充成功；
- **临时文件必清理**：成功、失败、异常路径都删，避免 Worker 盘被占满。
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import subprocess
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote
from uuid import UUID

from app.application.processing.ports import ObjectMissingError, StageArtifactStore
from app.application.processing.stages import StageFailure
from app.application.processing.video_decode_stage import DecodedFrame
from app.domain.processing.frame_boundaries import FrameBoundaryError, validate_frame_boundaries

if TYPE_CHECKING:
    from app.application.processing.ports import InputObjectReader

logger = logging.getLogger("ddp.processing.video_decode_adapter")

#: ffprobe 逐帧读取的默认帧数上限；与处理器 ``max_frames`` 保持同一口径。
DEFAULT_MAX_FRAMES = 100_000


class PngFrameMaterializer:
    """Worker 临时视频逐帧物化；对象键稳定，回读验证后才返回血缘事实。"""

    def __init__(
        self,
        store: StageArtifactStore,
        *,
        max_frame_bytes: int,
        timeout_seconds: int,
        budget_seconds: int,
    ) -> None:
        if min(max_frame_bytes, timeout_seconds, budget_seconds) <= 0:
            raise ValueError("帧字节上限与解码超时预算必须为正数")
        self._store = store
        self._max_frame_bytes = max_frame_bytes
        self._timeout = timeout_seconds
        self._budget = budget_seconds
        self._created: list[str] = []
        self._deadline: float | None = None

    def materialize(
        self,
        source: Path,
        frames: tuple[DecodedFrame, ...],
        *,
        project_id: UUID,
        asset_id: UUID,
        stream_id: str,
    ) -> tuple[DecodedFrame, ...]:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise StageFailure("ffmpeg_unavailable", "Worker 缺少 ffmpeg")
        if self._deadline is None:
            self._deadline = time.monotonic() + self._budget
        result: list[DecodedFrame] = []
        for frame in frames:
            remaining = self._deadline - time.monotonic()
            if remaining <= 0:
                raise StageFailure("frame_decode_budget_exceeded", "帧物化超过整段时间预算")
            if frame.decode_status != "OK":
                raise StageFailure("frame_decode_failed", "帧解码失败，不可生成完整血缘")
            with tempfile.TemporaryDirectory(prefix="ddp-frame-") as workdir:
                output = Path(workdir) / "frame.png"
                argv = [
                    ffmpeg,
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    str(source),
                    "-map",
                    "0:v:0",
                    "-vsync",
                    "0",
                    "-vf",
                    f"select=eq(n\\,{frame.index})",
                    "-frames:v",
                    "1",
                    "-fs",
                    str(self._max_frame_bytes + 1),
                    "-y",
                    str(output),
                ]
                try:
                    completed = subprocess.run(  # noqa: S603 - 固定 argv，禁止 shell
                        argv,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=min(self._timeout, remaining),
                        check=False,
                    )
                except (OSError, subprocess.TimeoutExpired) as exc:
                    raise StageFailure("frame_decode_failed", "ffmpeg 帧解码不可用") from exc
                if completed.returncode != 0 or not output.is_file():
                    raise StageFailure("frame_decode_failed", "ffmpeg 未产生完整帧图像")
                if not 0 < output.stat().st_size <= self._max_frame_bytes:
                    raise StageFailure("frame_bytes_invalid", "帧图像超过字节上限")
                data = output.read_bytes()
            if (
                not data.startswith(b"\x89PNG\r\n\x1a\n")
                or not 0 < len(data) <= self._max_frame_bytes
            ):
                raise StageFailure("frame_bytes_invalid", "PNG 帧签名或大小非法")
            key = (
                f"processing/video-frames/{project_id}/{asset_id}/"
                f"{quote(stream_id, safe='')}/{frame.index}.png"
            )
            digest = hashlib.sha256(data).hexdigest()
            try:
                existing = self._store.read_bytes(key, max_bytes=self._max_frame_bytes)
            except ObjectMissingError:
                # 先登记待补偿键；put 成功后回读失败也必须清理该键。
                self._created.append(key)
                self._store.put_bytes(key, data)
                existing = self._store.read_bytes(key, max_bytes=self._max_frame_bytes)
            if existing != data:
                raise StageFailure("frame_object_conflict", "确定性帧键内容与当前视频不一致")
            result.append(replace(frame, frame_object_ref=key, frame_hash=digest))
        return tuple(result)

    def abort(self) -> None:
        while self._created:
            self._store.delete_bytes(self._created[-1])
            self._created.pop()
        self._deadline = None

    def finish(self) -> None:
        self._created.clear()
        self._deadline = None


class FfprobeVideoDecoder:
    """用 ffprobe 逐帧读取 pts 的 ``VideoDecoder`` 实现。

    宽高/编码/像素格式/关键帧在逐帧探针里拿不到（探针只取 pts 与 media_type，
    刻意保持最小字段集），因此这些列如实留 ``None`` 而不是猜一个值——
    补全它们需要另一次流级探测，属于后续增量，不在本适配器里"顺手"混做。
    """

    def __init__(
        self,
        reader: InputObjectReader,
        *,
        max_object_bytes: int,
        max_frames: int = DEFAULT_MAX_FRAMES,
        materializer: PngFrameMaterializer | None = None,
    ) -> None:
        if max_object_bytes <= 0:
            raise ValueError("max_object_bytes 必须为正整数")
        if max_frames <= 0:
            raise ValueError("max_frames 必须为正整数")
        self._reader = reader
        self._max_object_bytes = max_object_bytes
        self._max_frames = max_frames
        self._materializer = materializer

    def abort(self) -> None:
        if self._materializer is not None:
            self._materializer.abort()

    def finish(self) -> None:
        if self._materializer is not None:
            self._materializer.finish()

    def decode(
        self,
        *,
        asset_id: UUID,
        storage_reference: str,
        stream_id: str,
        project_id: UUID | None = None,
    ) -> tuple[DecodedFrame, ...]:
        # 延迟导入：ddp_data 只在该适配器真正被使用时加载，
        # 避免纯领域/应用测试因缺少 data-platform 依赖而失败。
        from ddp_data.media.video_decode import VideoProbeError, probe_frames

        with tempfile.TemporaryDirectory(prefix="ddp-video-") as workdir:
            local = Path(workdir) / "source.bin"
            try:
                self._reader.download_to(
                    storage_reference,
                    local,
                    max_bytes=self._max_object_bytes,
                )
            except Exception as exc:  # noqa: BLE001 - 读取端口异常统一翻译为阶段失败
                raise StageFailure(
                    "video_object_unavailable",
                    f"视频对象读取失败（{asset_id}/{stream_id}）：{type(exc).__name__}",
                ) from exc

            if local.stat().st_size == 0:
                raise StageFailure(
                    "video_object_empty",
                    f"视频对象为空（{asset_id}/{stream_id}）",
                )

            try:
                frames = probe_frames(local, max_frames=self._max_frames)
            except VideoProbeError as exc:
                raise StageFailure(
                    "video_probe_failed",
                    f"逐帧探测失败（{asset_id}/{stream_id}）：{exc}",
                ) from exc

            if len(frames) > self._max_frames:
                raise StageFailure("video_frame_limit_exceeded", "视频帧数超过上限")
            decoded = tuple(
                DecodedFrame(
                    index=frame.index,
                    pts_time=frame.pts_time,
                    pts_time_raw=frame.pts_time_raw,
                    time_base=None,
                    width=None,
                    height=None,
                    codec=None,
                    pixel_format=None,
                    is_keyframe=False,
                    decode_status="OK",
                )
                for frame in frames
            )
            if self._materializer is None:
                return decoded
            if project_id is None:
                raise StageFailure("frame_project_missing", "物化帧需要服务端项目作用域")
            try:
                validate_frame_boundaries(decoded)
            except FrameBoundaryError as exc:
                raise StageFailure(exc.code, exc.message, retryable=False) from exc
            return self._materializer.materialize(
                local, decoded, project_id=project_id, asset_id=asset_id, stream_id=stream_id
            )


class RawAssetVideoResolver:
    """从运行的 ``input_refs``（对象 key）反查视频资产的 ``VideoInputResolver``。

    ``ProcessingRun`` 只保存 ``input_refs``（对象 key），不含资产 ID。本实现
    按 ``(project_id, object_key)`` 在 ``raw_assets`` 里查找，命中且
    ``content_type`` 以 ``video/`` 开头才认为是视频输入。

    **为什么不用 ``data_source_media_assets``**：处理运行的上游是 RawAsset
    （``raw_asset_id`` 经用例解析后落成 ``object_key``），MediaAsset 只是
    导入链的中间表；按 RawAsset 查才是唯一权威来源。
    """

    def __init__(self, session: object) -> None:
        self._session = session

    def resolve(self, run: object) -> tuple[tuple[UUID, str, str], ...]:
        from app.infrastructure.db.models.ingestion import RawAssetModel
        from sqlalchemy import select

        refs = tuple(getattr(run, "input_refs", None) or ())
        project_id = getattr(run, "project_id", None)
        if not refs or project_id is None:
            return ()

        rows = self._session.scalars(
            select(RawAssetModel)
            .where(RawAssetModel.project_id == project_id)
            .where(RawAssetModel.object_key.in_(refs))
        ).all()

        videos: list[tuple[UUID, str, str]] = []
        for row in rows:
            content_type = (row.content_type or "").lower()
            if not content_type.startswith("video/"):
                continue
            # 单相机资产：方向取内容类型尾段（video/mp4 → mp4）无法表达相机名，
            # 因此统一用 ``camera`` 列缺省值。多相机导入走 MediaAsset 链路，
            # 由后续增量扩展（此处不虚构相机名）。
            videos.append((row.id, row.object_key, "camera"))
        return tuple(videos)


__all__ = [
    "DEFAULT_MAX_FRAMES",
    "FfprobeVideoDecoder",
    "PngFrameMaterializer",
    "RawAssetVideoResolver",
]
