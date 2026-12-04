# LeRobot v3 真实 HF payload 读取证据

- 验收日期：2026-12-04
- 数据集：`lerobot/droid_100`
- 固定 revision：`87301a2d2e99340e2010c9ef0f1d8e780b08aaf9`
- 数据来源：Hugging Face 公开数据集；本证据只读，未写入 DDP 数据库/对象存储，也未发送机器人控制命令。
- 官方 reader：`lerobot==0.4.0`（源码 tag `v0.4.0`，commit `f25ac02e6c8fa9c467ab8462289e5f4aed3a2e85`）
- 运行环境：隔离环境 `/tmp/lerobot-verify-v04`，Python 3.12.16。

## 真实 payload

下载命令（固定 commit，不使用 `main`）：

```bash
/tmp/lerobot-verify-v04/bin/python - <<'PY'
from huggingface_hub import snapshot_download
snapshot_download(
    repo_id="lerobot/droid_100", repo_type="dataset",
    revision="87301a2d2e99340e2010c9ef0f1d8e780b08aaf9",
    local_dir="/tmp/droid100-v3",
    allow_patterns=["meta/info.json", "meta/stats.json", "meta/episodes/*",
                    "meta/tasks.parquet", "data/*", "videos/*"],
    max_workers=2,
)
PY
```

真实文件本体均存在并通过 SHA-256 校验，完整清单见 `evidence.json`。三个 MP4 合计约 440 MiB，未将其提交到仓库。

## 官方 reader 与 Parquet 对账

```bash
/tmp/lerobot-verify-v04/bin/python \
  docs/testing/evidence/2026-12-04-lerobot-v3-real-read/verify_real_payload.py \
  --root /tmp/droid100-v3
```

真实结果：

- 官方 `LeRobotDataset(repo_id="lerobot/droid_100", root="/tmp/droid100-v3", revision=<sha>, download_videos=False, video_backend="pyav")` 构造成功；`total_episodes=100`、`total_frames=32212`、`fps=15`，声明 3 路 video feature。
- Episode 0 的官方 metadata：`length=166`，`dataset_from_index=0`，`dataset_to_index=166`，三路视频时间范围均为 `0.0..11.066667` 秒。
- 真实 `data/chunk-000/file-000.parquet` 中 Episode 0 为 166 行，`index=0..165`、`frame_index=0..165`、`timestamp=0.0..11.0`，与 `length` 和 from/to 边界一致。
- 官方 reader 逐帧读取 Episode 0 的 166 个 data 行；三路视频均成功读取 `166/166` 帧。每帧 shape 为 `(3, 180, 320)`、dtype 为 `torch.float32`，像素值范围 `[0, 1]`；Parquet 的 episode/index/frame_index/timestamp 全部对账，无 mismatch。
- `ffprobe -count_frames` 对三路真实 MP4 均报告 `nb_frames=32212`、`nb_read_frames=32212`、`15/1 fps`、`duration=2147.466667` 秒；与全数据 32212 行一致。

## 后端 v3 预检

使用以下命令将同一真实 payload 送入既有 `preflight_v3_episode`：

```bash
PYTHONPATH=data-platform:backend backend/.venv/bin/python \
  docs/testing/evidence/2026-12-04-lerobot-v3-real-read/preflight_real_payload.py \
  --root /tmp/droid100-v3
```

- 通过 repo/revision、info/meta/data hash、Episode length/data row count、三路视频大小/hash/frame count、PTS 边界和时间 manifest 校验；返回 `status=UNVERIFIED` 是既有报告状态语义（预检不会把 reader 结果自动升级为 READY），不是 payload 读取失败。
- 实际三路视频对象 SHA-256 与 HF LFS OID 一致。

## 部署运行态边界

本证据的 payload 和官方 reader 在隔离 Worker 风格环境中真实执行，不能冒充部署 API 验收。部署环境只读探测仍需由远程 QA 在 `https://ddp-web.pages.dev` 及其可达后端 API、专用凭据下复验；当前没有把本地 reader 结果升级为部署通过。如部署 API TLS/凭据不可达，应保持 `BLOCKED`，不得用 fixture 或空 payload 替代。
