"""Episode 多视角真实视频流清单 HTTP 路由。"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.api.deps import get_project_scope
from app.api.v1.episode_dependencies import EpisodeUseCasesDep
from app.domain.identity.models import ProjectScope
from app.domain.ingestion.models import RawAsset

router = APIRouter(prefix="/projects/{project_id}", tags=["episode-media"])

ReadScope = Annotated[ProjectScope, Depends(get_project_scope)]
_MAX_CAMERA_STREAMS = 4
_CAMERA_ORDER = {
    "cam_head": 0,
    "cam_wrist_left": 1,
    "cam_wrist_right": 2,
    "cam_third_person": 3,
}


class CameraStreamItem(BaseModel):
    camera_id: str
    label: str
    asset_id: UUID
    stream_path: str
    width: int | None
    height: int | None
    fps: float | None
    duration_seconds: float | None
    source_dataset: str | None
    hf_video_key: str | None


class EpisodeCameraStreamsOut(BaseModel):
    episode_id: UUID
    source_dataset: str | None
    robot_type: str | None
    fps: float | None
    duration_seconds: float | None
    inherited_from_project: bool
    streams: list[CameraStreamItem]


def _asset_to_stream(asset: RawAsset, stream_url: str) -> CameraStreamItem:
    metadata: dict[str, Any] = dict(asset.raw_metadata)
    camera_id = str(metadata.get("camera_id") or asset.code)
    return CameraStreamItem(
        camera_id=camera_id,
        label=str(metadata.get("camera_label") or asset.original_filename),
        asset_id=asset.asset_id,
        stream_path=stream_url,
        width=int(metadata["width"]) if metadata.get("width") is not None else None,
        height=int(metadata["height"]) if metadata.get("height") is not None else None,
        fps=float(metadata["fps"]) if metadata.get("fps") is not None else None,
        duration_seconds=(
            float(metadata["duration_seconds"])
            if metadata.get("duration_seconds") is not None
            else None
        ),
        source_dataset=(
            str(metadata["source_dataset"]) if metadata.get("source_dataset") else None
        ),
        hf_video_key=(str(metadata["hf_video_key"]) if metadata.get("hf_video_key") else None),
    )


@router.get(
    "/episodes/{episode_id}/camera-streams",
    response_model=EpisodeCameraStreamsOut,
    summary="查询 Episode 关联的多视角真实视频流",
)
def list_episode_camera_streams(
    episode_id: UUID,
    request: Request,
    scope: ReadScope,
    use_cases: EpisodeUseCasesDep,
) -> EpisodeCameraStreamsOut:
    use_cases.episodes.get_episode(scope, episode_id)
    assets = use_cases.assets.list_for_episode(scope, episode_id)
    if len(assets) > _MAX_CAMERA_STREAMS:
        raise HTTPException(status_code=422, detail="Episode 多视角视频流不得超过 4 路")

    request_id = getattr(request.state, "request_id", None)
    streams = [
        _asset_to_stream(
            asset,
            use_cases.downloads.create_download_url(
                scope,
                asset.asset_id,
                request_id=request_id if isinstance(request_id, str) else None,
            ).url,
        )
        for asset in assets
    ]
    streams.sort(key=lambda item: _CAMERA_ORDER.get(item.camera_id, 99))
    first_metadata = dict(assets[0].raw_metadata) if assets else {}
    return EpisodeCameraStreamsOut(
        episode_id=episode_id,
        source_dataset=(
            str(first_metadata["source_dataset"]) if first_metadata.get("source_dataset") else None
        ),
        robot_type=(
            str(first_metadata["robot_type"]) if first_metadata.get("robot_type") else None
        ),
        fps=next((item.fps for item in streams if item.fps is not None), None),
        duration_seconds=next(
            (item.duration_seconds for item in streams if item.duration_seconds is not None),
            None,
        ),
        inherited_from_project=False,
        streams=streams,
    )
