"""标注帧定位只读端口；项目与 Episode 版本均由服务端提供。"""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.domain.identity.models import ProjectScope


class VideoFrameDirectory(Protocol):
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
        """返回起始帧与结束帧下一帧的归一化 PTS；缺事实必须抛错。"""
        ...
