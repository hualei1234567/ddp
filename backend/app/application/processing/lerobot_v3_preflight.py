"""LeRobot v3.0 公开数据的服务端准入预检。

预检只编排现有 Hugging Face/LeRobot 适配能力和已验签文件证据，不把 metadata
行或视频声明当作逐帧 payload。真实下载、Parquet 读取和视频解码应在 Worker 完成，
调用方把结果以本模块的数据类传入后再做 fail-closed 对账。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


class LeRobotV3PreflightError(ValueError):
    """LeRobot v3 文件或 Episode 证据未通过准入。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class V3VideoFileEvidence:
    """单路 MP4 的服务端下载/解码证据。"""

    stream_id: str
    path: str
    size_bytes: int
    sha256: str
    actual_frame_count: int
    first_pts_ns: int | None
    last_pts_ns: int | None


@dataclass(frozen=True, slots=True)
class V3PreflightReport:
    """已通过预检的不可变摘要；不包含文件本体。"""

    repo_id: str
    revision: str
    license: str | None
    is_gated: bool
    info_sha256: str
    episode_parquet_path: str
    episode_parquet_sha256: str
    episode_metadata_row_count: int
    data_frame_row_count: int
    video_files: tuple[V3VideoFileEvidence, ...]
    time_alignment_manifest: dict[str, object]
    # 预检本身不执行官方 LeRobot reader；真实样本读取完成前不可宣称 VERIFIED/READY。
    status: str = "UNVERIFIED"


def preflight_v3_episode(
    *,
    repo_id: str,
    revision: str,
    license: str | None,
    is_gated: bool,
    info: object,
    info_sha256: str,
    episode: object,
    episode_parquet_path: str,
    episode_parquet_sha256: str,
    episode_parquet_size_bytes: int,
    episode_metadata_row_count: int,
    data_frame_row_count: int,
    video_files: Sequence[V3VideoFileEvidence],
    max_video_file_bytes: int | None = None,
) -> V3PreflightReport:
    """检查一个 LeRobot v3 Episode 的元数据、文件和解码数量。

    ``episode_metadata_row_count`` 是 meta/episodes Parquet 的元数据行数，不能与
    ``data_frame_row_count``（数据表中的帧行数）混用；后者必须等于 ``episode.length``。
    ``expected_frame_count`` 只来自 ``episode.length``，``actual_frame_count`` 只来自
    Worker 的服务端解码证据；两者不一致时拒绝准入。时间范围来自复用的
    ``build_v3_time_alignment_manifest``，不可精确表示为纳秒时也会拒绝。
    """
    _validate_source(repo_id, revision, license, is_gated)
    if max_video_file_bytes is not None and not _positive_int(max_video_file_bytes):
        raise LeRobotV3PreflightError(
            "video_file_limit_invalid", "max_video_file_bytes 必须为正整数"
        )
    _validate_sha(info_sha256, "info_sha256")
    _validate_file_sha(episode_parquet_sha256, "episode_parquet_sha256")
    if not episode_parquet_path.startswith("meta/episodes/") or not episode_parquet_path.endswith(
        ".parquet"
    ):
        raise LeRobotV3PreflightError(
            "episode_parquet_path_invalid", "Episode Parquet 必须位于 meta/episodes/ 下"
        )
    if not _positive_int(episode_parquet_size_bytes):
        raise LeRobotV3PreflightError("episode_parquet_empty", "Episode Parquet 大小必须是正整数")
    if not _positive_int(episode_metadata_row_count) or not _positive_int(data_frame_row_count):
        raise LeRobotV3PreflightError(
            "episode_parquet_empty", "Episode Parquet 大小、元数据行数和数据帧行数必须为正数"
        )

    try:
        from ddp_data.lerobot import build_v3_time_alignment_manifest

        manifest = build_v3_time_alignment_manifest(
            dataset_id=repo_id,
            info=info,
            episode=episode,
        )
    except Exception as exc:
        if isinstance(exc, LeRobotV3PreflightError):
            raise
        raise LeRobotV3PreflightError(
            "lerobot_metadata_invalid", "LeRobot v3 info 或 Episode 元数据无效"
        ) from exc

    episode_map = _mapping(episode, "episode")
    declared_length = episode_map.get("length")
    if declared_length != data_frame_row_count:
        raise LeRobotV3PreflightError(
            "data_frame_row_count_mismatch",
            f"数据帧行数 {data_frame_row_count} 与 Episode length {declared_length} 不一致",
        )

    streams = _manifest_streams(manifest)
    evidence_by_stream: dict[str, V3VideoFileEvidence] = {}
    for evidence in video_files:
        if evidence.stream_id in evidence_by_stream:
            raise LeRobotV3PreflightError(
                "video_stream_duplicate", f"重复提供 video stream：{evidence.stream_id}"
            )
        evidence_by_stream[evidence.stream_id] = evidence

    manifest_stream_ids = {
        _required_text(stream.get("stream_id"), "stream_id") for stream in streams
    }
    if set(evidence_by_stream) != manifest_stream_ids:
        raise LeRobotV3PreflightError(
            "video_stream_set_mismatch",
            "服务端视频证据必须与 info.features 声明的 video 流完全一致",
        )

    for stream in streams:
        stream_id = _required_text(stream.get("stream_id"), "stream_id")
        evidence = evidence_by_stream[stream_id]
        _validate_video_evidence(evidence, stream, max_bytes=max_video_file_bytes)

    return V3PreflightReport(
        repo_id=repo_id,
        revision=revision,
        license=license,
        is_gated=is_gated,
        info_sha256=info_sha256,
        episode_parquet_path=episode_parquet_path,
        episode_parquet_sha256=episode_parquet_sha256,
        episode_metadata_row_count=episode_metadata_row_count,
        data_frame_row_count=data_frame_row_count,
        video_files=tuple(video_files),
        time_alignment_manifest=manifest,
    )


def _validate_source(repo_id: str, revision: str, license: str | None, is_gated: bool) -> None:
    try:
        from ddp_data.huggingface.adapter import parse_repo_id

        normalized = parse_repo_id(repo_id)
    except Exception as exc:
        raise LeRobotV3PreflightError("repo_id_invalid", "HF repo_id 必须是 owner/name") from exc
    if normalized != repo_id:
        raise LeRobotV3PreflightError("repo_id_invalid", "HF repo_id 不得包含首尾空白")
    if not _COMMIT_RE.fullmatch(revision):
        raise LeRobotV3PreflightError("revision_not_immutable", "revision 必须是 40 位 commit SHA")
    if license is not None and not license.strip():
        raise LeRobotV3PreflightError("license_invalid", "license 不能为空字符串")
    if not isinstance(is_gated, bool):
        raise LeRobotV3PreflightError("gated_invalid", "is_gated 必须是布尔值")


def _validate_sha(value: str, field: str) -> None:
    if not _SHA256_RE.fullmatch(value):
        raise LeRobotV3PreflightError("hash_invalid", f"{field} 必须是 sha256:<64 位小写十六进制>")


def _validate_file_sha(value: str, field: str) -> None:
    _validate_sha(value, field)


def _validate_video_evidence(
    evidence: V3VideoFileEvidence,
    stream: Mapping[str, object],
    *,
    max_bytes: int | None,
) -> None:
    if not evidence.path.startswith(f"videos/{evidence.stream_id}/") or not evidence.path.endswith(
        ".mp4"
    ):
        raise LeRobotV3PreflightError(
            "video_path_invalid", f"{evidence.stream_id} 的 MP4 路径不属于对应 videos 流"
        )
    if evidence.size_bytes <= 0:
        raise LeRobotV3PreflightError("video_file_empty", f"{evidence.stream_id} 的 MP4 为空")
    if max_bytes is not None and evidence.size_bytes > max_bytes:
        raise LeRobotV3PreflightError(
            "video_file_exceeds_limit",
            f"{evidence.stream_id} 的 MP4 超过登记大小上限 {max_bytes}",
        )
    _validate_file_sha(evidence.sha256, f"{evidence.stream_id}.sha256")
    if evidence.actual_frame_count <= 0:
        raise LeRobotV3PreflightError(
            "video_frame_count_zero", f"{evidence.stream_id} 没有服务端解码帧"
        )
    expected = stream.get("declared_frame_count")
    if evidence.actual_frame_count != expected:
        raise LeRobotV3PreflightError(
            "frame_count_mismatch",
            f"{evidence.stream_id} 实际帧数 {evidence.actual_frame_count} 与期望 {expected} 不一致",
        )
    if evidence.first_pts_ns is None or evidence.last_pts_ns is None:
        raise LeRobotV3PreflightError(
            "video_pts_missing", f"{evidence.stream_id} 缺少服务端 PTS 首尾边界"
        )
    if evidence.first_pts_ns < 0 or evidence.last_pts_ns < evidence.first_pts_ns:
        raise LeRobotV3PreflightError("video_pts_invalid", f"{evidence.stream_id} 的 PTS 边界无效")
    try:
        start = int(str(stream["start_time_ns"]))
        end = int(str(stream["end_time_ns"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise LeRobotV3PreflightError("manifest_invalid", "时间 manifest 缺少合法纳秒边界") from exc
    if evidence.first_pts_ns < start or evidence.last_pts_ns > end:
        raise LeRobotV3PreflightError(
            "video_pts_out_of_range", f"{evidence.stream_id} 的 PTS 超出源时间 manifest"
        )


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _manifest_streams(manifest: Mapping[str, object]) -> tuple[Mapping[str, object], ...]:
    groups = manifest.get("groups")
    if not isinstance(groups, list) or len(groups) != 1 or not isinstance(groups[0], Mapping):
        raise LeRobotV3PreflightError(
            "manifest_invalid", "时间 manifest 必须包含一个 Episode group"
        )
    streams = groups[0].get("streams")
    if not isinstance(streams, list) or not all(isinstance(item, Mapping) for item in streams):
        raise LeRobotV3PreflightError("manifest_invalid", "时间 manifest 缺少 streams")
    return tuple(streams)  # type: ignore[return-value]


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise LeRobotV3PreflightError("metadata_invalid", f"{field} 必须是对象")
    return value


def _required_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LeRobotV3PreflightError("metadata_invalid", f"{field} 必须是非空字符串")
    return value


__all__ = [
    "LeRobotV3PreflightError",
    "V3PreflightReport",
    "V3VideoFileEvidence",
    "preflight_v3_episode",
]
