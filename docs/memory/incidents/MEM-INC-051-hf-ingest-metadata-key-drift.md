### MEM-INC-051 | HF 导入元数据键名漂移会把真实多视角 Episode 卡在 PENDING

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-12-04`
- **适用范围**：项目 `DDP` | 环节 `真实 HF 多视角导入 → Episode 就绪 → 标注准入` | 批次/资产 `lerobot/aloha_static_coffee` | 密级 `内部`
- **核心结论（1-3句话说清是什么、定什么）**：Episode 就绪事实适配必须兼容真实导入产物的 `raw_metadata.camera_id` / `raw_metadata.fps`，不能只读取抽象字段 `camera` / `source_fps`。否则四路媒体虽可播放、帧索引虽已落库，readiness 仍会误报“机位缺失”并阻止标注样本集入选。
- **关键依据与细节（数据、实验、试采或排障事实）**：本机真实 HF Episode `289ec98d-e199-4ce2-937e-9c171e99667e` 关联 4 路 `VALID` MP4，四路 Range 均返回 `206 video/mp4`，帧索引为 `1808/1808`；修复前 `ready` 返回 `episode_not_ready/STREAM_INCOMPLETE`，因为 `_stream_from` 只读 `camera`。将事实映射改为 `camera` 回退 `camera_id`、`source_fps` 回退 `fps` 后，Episode 成功进入 `READY`，并完成真实 HF 样本集与标注验收任务创建。
- **影响与后续动作（对工期、成本、质量、SOP、脚本的影响及责任人/截止时间）**：所有真实导入适配器新增或变更元数据键时，必须同步 readiness 适配与真实格式回归测试；验收至少包含“对象可 Range、四路媒体清单、Episode READY、样本集 SNAPSHOTTED、帧索引统计”五项，不得只验证 signed URL 存在。

#### 工程扩展字段

- **check_ref**：`backend/app/application/episodes/readiness.py`
- **recurrence**：`1`
- **tags**：episode-readiness,metadata-contract,huggingface,le-robot,multiview,raw-assets,video-range
