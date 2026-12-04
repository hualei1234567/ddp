"""从 Hugging Face 真机数据集入库 4 视角真实视频并关联 Episode。"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import string
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

import boto3
from botocore.exceptions import ClientError
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402

SOURCE_DATASET = "lerobot/aloha_static_coffee"
TMP_DIR = Path(tempfile.gettempdir()) / "ddp-hf-aloha-real"

CAMERA_SPECS = [
    {
        "camera_id": "cam_head",
        "hf_key": "observation.images.cam_high",
        "label": "主视角 / 第一人称顶视 (cam_high)",
        "role": "CAMERA_HEAD",
        "code": "RAW-HF-ALOHA-CAM-HEAD",
    },
    {
        "camera_id": "cam_wrist_left",
        "hf_key": "observation.images.cam_left_wrist",
        "label": "左腕第一人称相机 (cam_left_wrist)",
        "role": "CAMERA_WRIST_LEFT",
        "code": "RAW-HF-ALOHA-CAM-WRIST-L",
    },
    {
        "camera_id": "cam_wrist_right",
        "hf_key": "observation.images.cam_right_wrist",
        "label": "右腕第一人称相机 (cam_right_wrist)",
        "role": "CAMERA_WRIST_RIGHT",
        "code": "RAW-HF-ALOHA-CAM-WRIST-R",
    },
    {
        "camera_id": "cam_third_person",
        "hf_key": "observation.images.cam_low",
        "label": "低位/前视全局相机 (cam_low)",
        "role": "CAMERA_THIRD_PERSON",
        "code": "RAW-HF-ALOHA-CAM-LOW",
    },
]


def _commit_sha(value: str) -> str:
    if len(value) != 40 or any(char not in string.hexdigits for char in value):
        raise argparse.ArgumentTypeError("HF revision 必须是 40 位 commit SHA")
    return value


def ensure_local_mp4(spec: dict[str, str], revision: str) -> Path:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    out = TMP_DIR / f"{spec['camera_id']}.mp4"
    if out.exists() and out.stat().st_size > 100_000:
        return out
    url = (
        f"https://huggingface.co/datasets/{SOURCE_DATASET}/resolve/{revision}/"
        f"videos/{spec['hf_key']}/chunk-000/file-000.mp4"
    )
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("未找到 ffmpeg，请先安装并加入 PATH")
    subprocess.run(  # noqa: S603
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-reconnect",
            "1",
            "-reconnect_streamed",
            "1",
            "-reconnect_delay_max",
            "2",
            "-ss",
            "0",
            "-t",
            "15",
            "-i",
            url,
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-movflags",
            "+faststart",
            str(out),
        ],
        check=True,
    )
    return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return f"sha256:{h.hexdigest()}"


def probe_video(path: Path) -> dict[str, float | int]:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        raise RuntimeError("未找到 ffprobe，请先安装并加入 PATH")
    res = subprocess.run(  # noqa: S603
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,nb_frames,duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    stream = json.loads(res.stdout)["streams"][0]
    num, den = stream["r_frame_rate"].split("/")
    fps = round(float(num) / max(float(den), 1.0), 2)
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": fps,
        "duration_seconds": round(float(stream["duration"]), 2),
        "nb_frames": int(
            stream.get("nb_frames") or round(float(stream["duration"]) * fps)
        ),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id", required=True, help="目标 DDP 项目 UUID")
    parser.add_argument("--uploaded-by", required=True, help="执行导入的用户 UUID")
    parser.add_argument("--episode-id", required=True, help="明确的目标 Episode UUID")
    parser.add_argument(
        "--hf-revision",
        required=True,
        type=_commit_sha,
        help="Hugging Face 数据集的 40 位 commit SHA",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    s3 = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
    )
    try:
        s3.head_bucket(Bucket=settings.s3_bucket)
    except ClientError:
        s3.create_bucket(Bucket=settings.s3_bucket)

    eng = create_engine(settings.database_url)
    now = datetime.now(UTC)

    ingested: list[dict[str, object]] = []
    for spec in CAMERA_SPECS:
        mp4 = ensure_local_mp4(spec, args.hf_revision)
        variant = TMP_DIR / f"{args.episode_id}-{spec['camera_id']}.mp4"
        if not variant.exists() or variant.stat().st_size <= 100_000:
            ffmpeg = shutil.which("ffmpeg")
            if ffmpeg is None:
                raise RuntimeError("未找到 ffmpeg，请先安装并加入 PATH")
            subprocess.run(  # noqa: S603
                [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "error",
                    "-i",
                    str(mp4),
                    "-map_metadata",
                    "-1",
                    "-metadata",
                    f"episode_id={args.episode_id}",
                    "-c",
                    "copy",
                    str(variant),
                ],
                check=True,
            )
        mp4 = variant
        digest = sha256_file(mp4)
        size_bytes = mp4.stat().st_size
        meta = probe_video(mp4)
        asset_id = uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"ddp:{args.project_id}:{args.episode_id}:{SOURCE_DATASET}:{spec['camera_id']}",
        )
        object_key = (
            f"raw/{args.project_id}/{now.year:04d}/{now.month:02d}/{now.day:02d}/"
            f"{asset_id}/content.mp4"
        )
        s3.upload_file(
            str(mp4),
            settings.s3_bucket,
            object_key,
            ExtraArgs={"ContentType": "video/mp4"},
        )
        raw_metadata = {
            "source_dataset": SOURCE_DATASET,
            "source_revision": args.hf_revision,
            "source_url": f"https://huggingface.co/datasets/{SOURCE_DATASET}",
            "robot_type": "aloha_dual_arm_real",
            "camera_id": spec["camera_id"],
            "camera_label": spec["label"],
            "hf_video_key": spec["hf_key"],
            "episode_id": args.episode_id,
            "real_robot": True,
            **meta,
        }
        ingested.append(
            {
                **spec,
                "code": f"{spec['code']}-{args.episode_id[:8]}",
                "asset_id": str(asset_id),
                "object_key": object_key,
                "sha256": digest,
                "size_bytes": size_bytes,
                "raw_metadata": raw_metadata,
                "duration_ns": int(meta["duration_seconds"] * 1_000_000_000),
            }
        )
        print(
            f"Uploaded {spec['camera_id']} -> "
            f"s3://{settings.s3_bucket}/{object_key} ({size_bytes} B)"
        )

    with eng.begin() as conn:
        for item in ingested:
            conn.execute(
                text(
                    """
                    INSERT INTO raw_assets (
                        id, project_id, code, source_type, original_filename,
                        object_key, size_bytes, content_type, format, sha256,
                        status, captured_at, ingested_at, storage_class,
                        raw_metadata, uploaded_by, version, created_at, updated_at,
                        created_by, updated_by
                    ) VALUES (
                        CAST(:id AS uuid), CAST(:project_id AS uuid), :code, 'IMPORT',
                        :filename, :object_key, :size_bytes, 'video/mp4', 'MP4', :sha256,
                        'VALIDATING', :now, :now, 'STANDARD',
                        CAST(:raw_metadata AS json), CAST(:user_id AS uuid), 1, :now, :now,
                        CAST(:user_id AS uuid), CAST(:user_id AS uuid)
                    )
                    ON CONFLICT (id) DO NOTHING
                    """
                ),
                {
                    "id": item["asset_id"],
                    "project_id": args.project_id,
                    "code": item["code"],
                    "filename": f"aloha_static_coffee_ep000_{item['camera_id']}.mp4",
                    "object_key": item["object_key"],
                    "size_bytes": item["size_bytes"],
                    "sha256": item["sha256"],
                    "now": now,
                    "raw_metadata": json.dumps(
                        item["raw_metadata"], ensure_ascii=False
                    ),
                    "user_id": args.uploaded_by,
                },
            )
            conn.execute(
                text(
                    """
                    UPDATE raw_assets
                    SET status = 'VALID',
                        verified_at = COALESCE(verified_at, :now),
                        raw_metadata = CAST(:raw_metadata AS json),
                        updated_at = :now
                    WHERE id = CAST(:id AS uuid)
                      AND project_id = CAST(:project_id AS uuid)
                    """
                ),
                {
                    "id": item["asset_id"],
                    "project_id": args.project_id,
                    "now": now,
                    "raw_metadata": json.dumps(
                        item["raw_metadata"], ensure_ascii=False
                    ),
                },
            )

        episode = conn.execute(
            text(
                """
                SELECT id, status FROM episodes
                WHERE project_id = CAST(:project_id AS uuid)
                  AND id = CAST(:episode_id AS uuid)
                """
            ),
            {"project_id": args.project_id, "episode_id": args.episode_id},
        ).first()
        if episode is None:
            raise ValueError("目标 Episode 不存在或不属于目标项目")
        if episode.status not in {"PENDING", "READY"}:
            raise ValueError("目标 Episode 已冻结，拒绝写入媒体关联")

        linked_count = 0
        for item in ingested:
            exists = conn.execute(
                text(
                    """
                    SELECT 1 FROM episode_raw_assets
                    WHERE project_id = CAST(:pid AS uuid)
                      AND episode_id = CAST(:eid AS uuid)
                      AND asset_id = CAST(:aid AS uuid)
                    """
                ),
                {
                    "pid": args.project_id,
                    "eid": args.episode_id,
                    "aid": item["asset_id"],
                },
            ).first()
            if not exists:
                conn.execute(
                    text(
                        """
                        INSERT INTO episode_raw_assets (
                            project_id, episode_id, asset_id, role,
                            start_time_ns, end_time_ns, sha256_snapshot, size_bytes_snapshot
                        ) VALUES (
                            CAST(:pid AS uuid), CAST(:eid AS uuid), CAST(:aid AS uuid),
                            :role, 0, :end_ns, :sha256, :size_bytes
                        )
                        """
                    ),
                    {
                        "pid": args.project_id,
                        "eid": args.episode_id,
                        "aid": item["asset_id"],
                        "role": item["role"],
                        "end_ns": item["duration_ns"],
                        "sha256": item["sha256"],
                        "size_bytes": item["size_bytes"],
                    },
                )
                linked_count += 1
        print(
            "Ingested 4 real HF ALOHA raw_assets and linked "
            f"{linked_count} rows to Episode {args.episode_id}."
        )


if __name__ == "__main__":
    main()
