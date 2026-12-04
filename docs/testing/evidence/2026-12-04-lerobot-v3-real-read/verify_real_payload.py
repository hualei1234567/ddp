"""读取固定 revision 的真实 LeRobot v3 payload 并执行 Episode 0 对账。"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from lerobot.datasets.lerobot_dataset import LeRobotDataset

DEFAULT_REVISION = "87301a2d2e99340e2010c9ef0f1d8e780b08aaf9"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--revision", default=DEFAULT_REVISION)
    args = parser.parse_args()

    root = args.root
    dataset = LeRobotDataset(
        "lerobot/droid_100",
        root=root,
        revision=args.revision,
        download_videos=False,
        video_backend="pyav",
    )
    data = pq.read_table(root / "data/chunk-000/file-000.parquet")
    episode_rows = data.filter(pc.equal(data["episode_index"], 0))
    episode_indices = [item.as_py() for item in episode_rows["index"]]
    frame_indices = [item.as_py() for item in episode_rows["frame_index"]]
    timestamps = [float(item.as_py()) for item in episode_rows["timestamp"]]

    mismatches: list[object] = []
    decoded_counts = {key: 0 for key in dataset.meta.video_keys}
    for expected_index, expected_frame, expected_timestamp in zip(
        episode_indices, frame_indices, timestamps, strict=True
    ):
        item = dataset[expected_index]
        if (
            item["episode_index"].item() != 0
            or item["index"].item() != expected_index
            or item["frame_index"].item() != expected_frame
            or abs(item["timestamp"].item() - expected_timestamp) > 1e-6
        ):
            mismatches.append(expected_index)
        for key in dataset.meta.video_keys:
            frame = item[key]
            if tuple(frame.shape) != (3, 180, 320) or str(frame.dtype) != "torch.float32":
                mismatches.append((expected_index, key, tuple(frame.shape), str(frame.dtype)))
            decoded_counts[key] += 1

    ffprobe = {}
    for key in dataset.meta.video_keys:
        path = root / dataset.meta.get_video_file_path(0, key)
        command = [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=nb_read_frames,r_frame_rate,duration",
            "-of",
            "json",
            str(path),
        ]
        result = subprocess.run(command, check=True, capture_output=True, text=True)  # noqa: S603
        stream = json.loads(result.stdout)["streams"][0]
        ffprobe[key] = stream

    print(
        json.dumps(
            {
                "reader": "lerobot==0.4.0",
                "revision": args.revision,
                "total_episodes": dataset.num_episodes,
                "total_frames": dataset.num_frames,
                "fps": dataset.fps,
                "episode0_data_rows": len(episode_indices),
                "episode0_index_range": [episode_indices[0], episode_indices[-1]],
                "episode0_frame_index_range": [frame_indices[0], frame_indices[-1]],
                "decoded_counts": decoded_counts,
                "ffprobe": ffprobe,
                "mismatches": mismatches,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
