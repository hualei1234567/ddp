### MEM-INC-050 | 处理阶段不得声明未写入对象存储的帧索引产物

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-12-04`
- **适用范围**：项目 `DDP` | 环节 `VIDEO_DECODE 产物登记` | 批次/资产 `真实 HF 多视角视频` | 密级 `内部`
- **核心结论（1-3句话说清是什么、定什么）**：`StageOutcome.output_refs` 只能引用已真实写入并可回查的对象或数据库权威引用。若阶段只把帧索引写入 `video_frames`，不能同时声称存在未生成的 JSON 对象和 `processing_artifacts` 记录。
- **关键依据与细节（数据、实验、试采或排障事实）**：VIDEO_DECODE 曾构造 `processing/video-frames/<asset>/<stream>.json` 产物描述，却没有对象存储写入和产物登记，导致运行输出引用悬空；修复为仅返回阶段日志，服务端帧查询继续以 `video_frames` 为权威来源。
- **影响与后续动作（对工期、成本、质量、SOP、脚本的影响及责任人/截止时间）**：未来若需要 JSON 帧索引产物，必须同时注入对象存储、序列化、Hash/size 和 artifact 登记，并补对象存在性验收，不能只恢复 output_refs。

#### 工程扩展字段

- **check_ref**：`backend/app/application/processing/video_decode_stage.py`
- **recurrence**：`1`
- **tags**：processing-pipeline,video-decode,artifact,lineage,output-ref,video-frames
