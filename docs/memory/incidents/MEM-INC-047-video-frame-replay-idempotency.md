### MEM-INC-047 | VIDEO_DECODE 重试必须复用已落库帧索引

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-12-04`
- **适用范围**：项目 `DDP` | 环节 `处理流水线 / VIDEO_DECODE` | 批次/资产 `真实 HF ALOHA 多视角视频` | 密级 `内部`
- **核心结论（1-3句话说清是什么、定什么）**：处理运行在 `VIDEO_DECODE` 阶段失败后重试时，必须按 `(project_id, asset_id, stream_id, frame_index)` 复用已存在的帧索引，只补齐缺失帧，不能直接重复插入。阶段重试必须保持幂等，否则唯一约束会把已经成功的帧解析误判为失败。
- **关键依据与细节（数据、实验、试采或排障事实）**：真实四路 HF ALOHA 运行首次已写入每路 452 帧，后续重试触发 `uq_video_frames_project_asset_stream_frame` 唯一键冲突，且错误摘要过长进一步遮蔽了原始原因；修复后新增 `test_replaying_frames_is_idempotent`，真实重排四路运行均 `SUCCEEDED`，每路 452 帧，干净 Episode 的服务端帧总数为 1808。
- **影响与后续动作（对工期、成本、质量、SOP、脚本的影响及责任人/截止时间）**：任何新增帧索引唯一约束或视频解码重试逻辑都必须先覆盖同一资产、同一流、同一帧的重复执行；不得通过删除既有帧或放宽唯一约束规避重试冲突。

#### 工程扩展字段

- **check_ref**：`backend/app/application/processing/video_decode_stage.py`（回归测试：`backend/tests/unit/test_video_decode_stage.py::test_replaying_frames_is_idempotent`）
- **recurrence**：`1`
- **tags**：processing-pipeline,video-decode,idempotency,video-frames,unique-constraint,retry
