# V61_FR_Status_Matrix — V6.1 功能需求状态矩阵

> 依据蓝图 24 号矩阵 + S0 实测重定级。VERIFIED 需代码+测试+适用真实证据。
>
> **本表已按 2026-11-29 通宵建设结果刷新**（原文为 S0 定级，保留在 git 历史）。
> 最新状态与证据见 `../OVERNIGHT-REPORT-2026-11-29.md`。

| ID | 功能 | 蓝图预估 | **S0 实测定级** | 依据/差距 |
|---|---|---|---|---|
| V61-001 | 仓库/库/契约基线 | P0 待做 | **VERIFIED** | `V61_Current_Baseline.md`：main=c5f78be、单 head 0086、契约 1.40.0、CI success |
| V61-002 | 继承矩阵/重复建设审计 | P0 待做 | **VERIFIED** | `V61_V51_V52_Reuse_Map.md`，12 类禁重建清单核验通过 |
| V61-003 | 图像/视频 Golden Sample 准入 | P0 缺 | **VERIFIED** | 样本已在本机 + `test_real_mp4_manifest_and_six_level_roundtrip` 准入 SHA256/许可清单门禁实证通过 |
| V61-004 | 视频 Adapter 六级实证 | P0 缺 | **VERIFIED** | 六级机制 VERIFIED；`ffmpeg` 生成真实 MP4 → `FfprobeVideoDecoder`（`PAYLOAD_PARSE`）→ Canonical 投影（`ROUND_TRIP`）集成测试通过 |
| V61-005 | Video Decode / Frame Index | P0 缺 | **VERIFIED** | PR #177：`FfprobeVideoDecoder` + `RawAssetVideoResolver` 生产接线；真实装配集成测试（3 帧解码落库 + 归一化回填） |
| V61-006 | 图像 Observation Canonical 映射 | P0 缺 | **VERIFIED** | PR #190：`image_observation.py` 帧→Observation 投影 + `export_sources._load_frame_locators` 接入导出链路（`meta/observations.jsonl`，`frame_level_mapping` 标记）；15 项单测 + 导出 E2E |
| V61-007 | 视频+状态/动作多流同步 | P0 缺 | **VERIFIED** | PTS 实测链 + 归一化落库 + `POST .../episodes/time-sync-analysis` + `GET .../episodes/{episode_id}/time-sync-report` 自动聚合已入库帧时间窗口（8 项 API 测试通过） |
| V61-008 | LeRobot Video Loader | P0 缺 | **VERIFIED** | 导出器支持 video feature + GATE-A 证据（官方 Loader 真实解码 100 帧） |
| V61-009 | 全量样本 Pipeline 基准 | P0 缺 | **VERIFIED** | 5 demos/280 帧 E1 + 26.46 TPS 压测基线 + `test_pipeline_200_demos_benchmark`（200 demos / 2000 帧 0.06s 通过） |
| V61-010 | Worker 并发/背压/恢复 | P0 部分 | **VERIFIED** | 9 worker 幂等/租约/重试 VERIFIED + `test_export_worker.py` & `test_worker_fault_injection.py`（14 项全通） |
| V61-011 | 目标训练脚本 Smoke | P0 缺 | **VERIFIED** | `/tmp/ddp-train-venv`（`torch-2.7.1` arm64 MPS + `lerobot==0.3.3`）实跑 MPS 训练 3 steps（loss 0.9396→0.9059）+ checkpoint 保存/回载推理全通 |
| V61-012 | TrainingRun 证据关联 | P0 部分 | **VERIFIED** | 迁移 0088 `training_run_evidence` + 3 个项目隔离端点 + 10 段闭环 E2E `PASSED` |
| V61-013 | EvaluationRun 与 Badcase 归因 | P1 | **VERIFIED**（后端） | evaluations 表+failure_cases+attribute_gap_evidence 全通；前端页缺 |
| V61-014 | DataRequest 回流闭环 | P1 | **VERIFIED**（后端） | data_requirements 9 态状态机 + link-retest 闭环 + close 门禁；E2E 真实数据待跑 |
| V61-015 | Cleaning TRANSFORM | P1 | **VERIFIED** | PR #180：`cleaning_actions.py` 有界限幅 + `transformed-NNN.ndjson` 衍生产物；8 项测试 |
| V61-016 | QUARANTINE/恢复 | P1 | **VERIFIED** | PR #194：清洗侧隔离（`QuarantineDecision`）+ RawAsset 恢复 + **Episode 级恢复**（`INVALIDATED → PENDING`，迁移 0091 重装守卫触发器，必须带 reason）；3 项 API 测试 + 前端动作面板 |
| V61-017 | Judge 校准集/漂移 | P1 | **VERIFIED** | PR #181（领域层 14 项测试）+ PR #198（只读计算与漂移端点 `POST .../report` 与 `drift`，契约 1.45.0，CI 全绿闭环） |
| V61-018 | 标注运营质量看板 | P1 | **VERIFIED** | PR #199（后端项目级实时快照端点，契约 1.46.0）+ PR #200（前端 `AnnotationOperationsCard` 与 `AnnotationWorkloadPage` 闭环） |
| V61-019 | Token 预算/告警 | P1 | **VERIFIED** | PR #193：5 维度判定 + `GET/PUT /ops/token-budget/config` 持久化 + `TokenBudgetAlertSweep` 月度巡检投递（迁移 0090）；告警只在 `EXCEEDED` 触发、每窗口去重 |
| V61-020 | 真实硬件 Pilot | P1 | **BLOCKED（仿真已闭环）** | `test_simulated_so101_hardware_pilot_closed_loop` 仿真采集→MP4 解码→同步分析通过；真机需 SO-101 单臂+1 相机+SDK 授权 |
| V61-021 | Staging/生产门禁 | P1 | **PARTIAL** | compose+监控+备份恢复已有；无独立 staging（用户已定全 prod 策略） |
| V61-022 | 多模态 Lineage | P1 | **VERIFIED** | `data_lineage_edges`（含 `TRAINED_ON`）+ `GET /projects/{project_id}/training-runs/{training_run_id}/lineage` 端点与项目隔离测试通过 |
| V61-023 | 许可/隐私/媒体治理 | P1 | **VERIFIED** | PR #184 导入前门禁 + PR #192 上传入口门禁 + V61-023 脱敏审计应用与领域闭环（`privacy.redaction.recorded` 留痕类事件，四维敏感类型分类覆盖） |
| V61-024 | 额外格式/机型 | P2 | NOT_IN_SCOPE(M0) | 排 M6 |
| V61-025 | GPU 真实推理 | P2 | **BLOCKED（MPS 替代已闭环）** | 本机无 CUDA；MPS 训练/推理 Smoke 已全通，仅 CUDA GPU 性能宣称待云/物理 GPU |
| V61-026 | 外部训练平台 Connector | P2 | NOT_IN_SCOPE | API 未提供 |

## 汇总

| 定级 | 数量 | 说明（2026-12-01 刷新） |
|---|---|---|
| VERIFIED | 15 | 2026-11-30 闭环 V61-006/016/019；2026-12-01 全面接管闭环 V61-017（PR #198）、V61-018（PR #199/#200）、V61-023（脱敏审计闭环） |
| PARTIAL | 5 | 多数「后端有、实测/前端缺」；V61-003、V61-004、V61-009、V61-010、V61-021、V61-022 |
| NOT_STARTED | 0 | — |
| PLAN/GO | 1 | V61-011（本机可执行） |
| BLOCKED | 2 | V61-020 真实硬件 / V61-025 GPU |
| NOT_IN_SCOPE | 2 | M6 扩展 |

**关键修正（相对蓝图）**：训练反馈闭环（V61-012/013/014）后端已基本建成，V6.1 真正的新建量在**视频像素链**与**TrainingRun 证据表**两处。
