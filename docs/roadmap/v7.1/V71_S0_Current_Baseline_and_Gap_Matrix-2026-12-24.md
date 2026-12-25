# DDP V7.1 S0：当前基线与差距矩阵

> 审计日期：2026-12-24
>
> 状态口径：`VERIFIED`=有当前代码/命令/测试证据；`PARTIAL`=实现或局部证据存在但闭环不完整；`UNVERIFIED`=代码存在但当前无有效运行证据；`BLOCKED`=外部条件缺失；`NOT RUN`=本轮未执行；`PLANNED`=蓝图目标，尚未实现。
>
> 本文是 S0 基线，不是 V7.1 最终验收报告。历史报告只作为快照，不替代当前 HEAD 证据。

## 1. 基线冻结指针

| 项目 | 当前事实 | 状态 | 证据/说明 |
|---|---|---|---|
| 分支 | `fix/annotation-sample-set-pagination` | VERIFIED | `git branch --show-current` |
| HEAD | `9f61cf599196965926a6db6d7d47c17be7239782` | VERIFIED | 架构审计命令结果 |
| 工作区 | 有未跟踪 `.codex/`、`.planning/`、`.vscode/`、`backend/.coverage` 及本轮审计报告 | PARTIAL | 不能作为发布冻结基线；既有用户资产不清理 |
| Alembic head | `0095 (head)`，单 head | VERIFIED | `cd backend && .venv/bin/alembic heads` |
| OpenAPI | `1.48.0` | VERIFIED | `packages/contracts/openapi.yaml:1-5` |
| Canonical | 实现为 `ddp.canonical/1.1.0`；标准文档仍有 draft 状态 | PARTIAL | `data-platform/ddp_data/canonical/v1.py`、`docs/data-standards/Canonical草案.md` |
| Outbox | 扫描 275 类事件，7 个投递类事件自检通过 | VERIFIED | `python3 scripts/check_outbox_events.py` |
| 记忆库 | 64 张 ACTIVE 卡片，check_memory 通过 | VERIFIED | `python3 scripts/check_memory.py` |
| 全量门禁 | `COVERAGE_FILE=/tmp/ddp-v71-baseline.coverage make check` 退出 0；coverage 92.0%；前端 180 passed/4 skipped；末尾“全部检查通过” | VERIFIED（当前 HEAD） | 已避开覆盖现有 `backend/.coverage`；输出有 React/JSDOM 与 bundle warning，但无失败 |

## 2. V7.1 能力闭环矩阵

| 能力域 | 状态 | 已有闭环 | 当前未闭环/风险 | 下一验收 |
|---|---|---|---|---|
| 数据接入/解析 | PARTIAL | 数据源登记、许可/revision、幂等导入、RawAsset、JSONL/HF Adapter | HDF5/MCAP/rosbag/Parquet/MP4 探测未全部接入统一语义 Adapter；真实 HF 脚本绕过 HTTP 主链 | `QA-V71-B1`：固定 Golden Sample，在 PG+MinIO 重复跑登记→上传→Worker→Episode |
| Episode/视频/Processing | VERIFIED（软件链） | 导入成功事件物化 Episode、视频解码、帧索引、时间归一化、recover | 当前提交的部署态 G0–G5、真实硬件时钟/标定仍无证据 | `QA-V71-C1`：Hash/PTS/帧引用/Observation-Action/Loader 对账 |
| 标注工作流 | VERIFIED（实现）/PARTIAL（业务证据） | Schema、样本集、任务、分配、提交、复核、仲裁、帧权威校验 | 真实来源绑定、部署态落库、黄金题熔断与解除未形成当前提交证据 | `QA-V71-D1`：真实栈任务→提交→复核→仲裁→审计回读 |
| QC/质量门禁 | VERIFIED（实现）/PARTIAL（运营证据） | 质量规则、Finding、同步/异步运行、重跑、差异、Worker、前端 | 真实部署阈值和长期运营效果未重验 | 纳入 B1/D1 的质量记录与下钻证据 |
| Dataset/Export | PARTIAL | Dataset 版本、质量门禁、Manifest、Lineage、媒体索引、`observations.jsonl`、显式绑定 artifact 读取适配、FRAMES 分流代码 | 全量真实 DatasetItem/StageArtifact/Loader 未验收；旧 METADATA_ONLY 仍是默认兼容路径 | `QA-V71-C1/E1`：冻结版本+帧级导出+官方 Loader |
| Lineage | VERIFIED（实现） | RawAsset→Processing→Episode→Annotation→DatasetVersion→TrainingRun 等查询/写边 | 运营级全链路反查需在 Golden Path 真实证据中补齐 | B1/E1 反查完整链路和 hash |
| Training/ModelOps | PARTIAL | TrainingRequest、交付、证据入库、评测、反馈、DataRequest | 真实训练脚本/GPU/外部平台未验证；进程内替身不能升格为真实训练 | `QA-V71-E1/F1`：真实 Batch/forward/Loss/optimizer/Checkpoint reload |
| Badcase/DataRequest | PARTIAL | API/领域闭环和历史进程内证据 | 真实评测驱动的新 Dataset、前后指标改善/回归未验证 | E1/F1 完成真实回流对比 |
| UI/UX 工作台 | PARTIAL | 页面、API client、组件解析和多状态测试存在 | 六类工作台真实 API 用户旅程、媒体、长任务、下钻和无假数据未全验收 | `QA-V71-G1`：真实栈旅程及状态矩阵 |
| 权限/项目隔离 | VERIFIED（代码与测试）/PARTIAL（部署证据） | JWT、ProjectScope、角色动作、跨项目拒绝、审计、RBAC E2E 设计 | 公网/部署态媒体、任务分配和跨项目 E2E 未验证 | D1/G1 真实直 API + UI 成对 403/404 |
| 监控/告警 | PARTIAL | health、metrics、Prometheus/Alertmanager、OTel、Outbox 告警 | 依赖健康只覆盖 PostgreSQL；Worker/MinIO/Redis/外部 Adapter/公网抓取未统一 | H1：readiness/worker-health/队列/对象一致性演练 |
| 可靠性/恢复 | PARTIAL | 部分 Worker lease、失败落库、重试、故障测试 | Worker lease/retry/DLQ 不统一；DB 备份不等于 MinIO 恢复；RPO/RTO 未实测 | `QA-V71-H1`：恢复引用、hash、对象可读性和 RPO/RTO |

## 3. S0 结论：已闭环与未闭环

### 可认定的局部闭环

- 代码分层、API 路由、标注/QC/Lineage/权限的核心实现和定向测试资产已存在。
- Episode 物化、视频处理和帧权威逻辑已进入 Worker 装配，不再只是孤立代码。
- 静态工程门禁中的脚本语法、secret、outbox 事件归类、Canonical 生成物、记忆库、Adapter capability、Alembic 单 head 已有当前命令证据。

### 不能认定为 V7.1 收官的项目

- 当前工作区未冻结，完整 `make check` 尚未结束，不能做发布判定。
- 真实 Golden Path 尚未在当前 HEAD 绑定 PG+MinIO、幂等、失败恢复和全链路回查证据。
- 默认帧级 LeRobot 导出、官方 Loader 逐帧消费和目标训练脚本实际消费未在当前提交闭环。
- Badcase→DataRequest→补数据/补标→新 Dataset→复测对比只有进程内/替身历史证据。
- 稳定部署媒体入口、真实权限 E2E、对象存储恢复、RPO/RTO、真实硬件 Pilot 和目标 GPU/外部训练环境未验证。
- V7.1 本身没有独立契约版本或“已交付”标记；应以本目录基线、任务卡和证据索引推进，不倒推版本已完成。

## 4. V7.1 执行 DAG 与任务板

| ID | 优先级 | 波次 | 任务 | 允许修改范围 | 依赖 | 完成判据 | 状态 |
|---|---:|---|---|---|---|---|---|
| V71-M0-01 | P0 | M0 | 当前基线、证据索引、差距矩阵 | `docs/roadmap/v7.1/**`、审计报告 | 无 | HEAD/迁移/契约/Canonical/门禁指针与证据状态可追溯 | VERIFIED |
| V71-M0-02 | P0 | M0 | 契约差异归因表 | `docs/architecture/**`，不直接 bump 契约 | M0-01 | runtime-only、accepted、known defect、需修复逐项归因 | IN_PROGRESS：已落盘初版，待逐项 Owner 决策 |
| V71-M0-03 | P0 | M0 | Worker/事件/部署/告警矩阵 | `docs/architecture/**` | M0-01 | producer/consumer/lease/retry/DLQ/compose/alert 全量映射 | PLANNED |
| V71-M1-01 | P0 | M1 | Golden Path 真实复验 | `docs/testing/evidence/**`、专用测试/脚本目录 | M0 | 固定来源/revision/license/hash；PG+MinIO 全链路、幂等、恢复、Lineage 反查 | BLOCKED：需批准的真实栈/样本 |
| V71-M2-01 | P1 | M2 | G0–G5 多模态复验 | `docs/testing/evidence/**`、数据处理测试 | M1 | 文件/hash、探测、解码、同步、Dataset 引用、官方 Loader 帧读取 | PLANNED |
| V71-M3-01 | P1 | M3 | 帧级 LeRobot 导出接线评估 | `backend/app/domain/datasets/**`、`data-platform/**`、对应 tests | M0/M2；契约/Schema 变更需单 Owner | 确认 frames 是否包含真实 observation/action | BLOCKED：`FrameLocator` 只有索引，已用 48+13 个目标测试证明现有 writer 绿 |
| V71-M3-02-A | P1 | M3 | parser 完整性护栏 | `data-platform/ddp_data/lerobot/**`、对应 tests | M0 | 重复/缺口/非法值/非递增时间戳显式失败 | VERIFIED：27 passed，ruff/format/diff check 通过 |
| V71-M3-02-B | P1 | M3 | ProcessingArtifact→Episode 显式绑定 schema、ORM、仓储、Application service | `backend/app/domain/processing/**`、`backend/app/application/processing/**`、`backend/app/infrastructure/**`、`backend/migrations/versions/0096_*.py`、tests | M0；migration 单 Owner；不执行升级 | 显式 `episode_refs`、项目隔离、幂等/冲突拒绝、历史空绑定兼容 | IN_PROGRESS：domain/ORM/repository/0096/service/静态测试已完成；Alembic upgrade/downgrade 未执行 |
| V71-M3-02-C | P1 | M3 | STREAM provenance 自描述 | `backend/app/application/processing/stream_extraction_stage.py`、对应 tests | M3-02-B | NDJSON `_meta` 写真实 demo_index/source_ref/UNBOUND，不伪造 Episode | VERIFIED：17 passed/2 skipped，ruff/format/diff check 通过 |
| V71-M3-02-D | P1 | M3 | 绑定接入 Segmentation + FRAMES Export Worker | `backend/app/application/processing/**`、`backend/app/application/datasets/**`、`backend/app/infrastructure/**`、对应 tests | M3-02-B/C；需真实明确映射 | 仅显式映射绑定；真实对象 Hash/帧结构/全量 Episode 通过后才 FRAMES；默认 METADATA_ONLY 不变 | BLOCKED：尚未接 Segmentation/Export Worker，官方 Loader 与真实 StageArtifact 全链路未验证 |
| V71-M3-03-A | P1 | M3 | 显式绑定 FrameArtifact 只读读取适配 | `backend/app/application/datasets/frame_artifact_reader.py`、对应 tests | M3-02-B/C | 按 episode_refs 唯一选择 artifact；size/hash/对象/帧解析/时间证据 fail-closed；不创建 ExportArtifact | VERIFIED：14 项目标测试 + 全量 make check 通过；未接 Export Worker |
| V71-M3-03-B | P1 | M3 | HDF5 完整逐帧提取与时间证据 | `backend/app/application/processing/stream_extraction_stage.py`、对应 tests | M3-02-C | 512 仅为分片大小；完整读取、禁止静默截断；源 timestamp/FPS 证据写入 provenance；超 demo 数显式失败 | VERIFIED（软件层）：目标测试与全量 make check 通过；真实 HDF5/官方 Loader 仍待外部验收 |
| V71-M3-04-A | P1 | M3 | ExportJob loadable_scope 服务端结果快照 | `backend/app/domain/datasets/**`、`backend/app/infrastructure/db/models/export_jobs.py`、`backend/migrations/versions/0098_*.py`、tests | M3-03；migration 单 Owner | 历史默认 METADATA_ONLY；scope 不由客户端提交；迁移双库 roundtrip | VERIFIED（源码/迁移测试）：migration tests 通过；未执行生产升级 |
| V71-M3-05-A | P1 | M3 | FrameArtifactReader→ExportExecution→FRAMES 分流 | `backend/app/application/datasets/frame_export.py`、`export_execution.py`、`backend/app/workers/exports.py`、tests | M3-03/M3-04；全量绑定/事实闸口 | 全无绑定保留 METADATA_ONLY；全量成功生成 FRAMES；部分失败整批 fail-closed；Loader 仍独立验证 | PARTIAL：目标/全量本地门禁通过；真实 StageArtifact、官方 Loader、生产 Worker 尚未验收 |
| V71-M4-01 | P1 | M4 | 真实训练/Badcase 回流 | `docs/testing/evidence/**`、既有训练/反馈入口 | M1/M3 | 训练证据、评测、Badcase、DataRequest、新 Dataset、前后对比 | BLOCKED：需训练环境 |
| V71-M5-01 | P1 | M5 | 六类工作台产品化验收 | `apps/web/src/pages/**`、组件测试；路由单 Owner | M1 | 真实 API、状态矩阵、长任务、下钻、无假数据 | PLANNED |
| V71-M6-01 | P1 | M6 | Worker/对象存储/观测可靠性 | `backend/app/workers/**`、`scripts/ops/**`、`infra/monitoring/**`、tests | M0；共享契约/迁移串行 | 重复/超时/崩溃重投/DLQ、对象一致性、readiness/health、告警证据 | PLANNED |
| V71-M7-01 | P0 | M7 | Final Acceptance Report | `docs/roadmap/v7.1/**`、evidence index | M1–M6 | P0 全关，P1 关闭或用户批准延期，E0–E3 证据明确 | BLOCKED |

## 5. 并行边界与 Owner

- 可并行：文档基线、事件/Worker 矩阵、只读对象一致性扫描、非共享目录的测试补齐、前端页面内部实现、Application Port 抽取（各自 disjoint worktree）。
- 必须串行：契约版本与 OpenAPI、Alembic 迁移、权限矩阵、事件契约、Canonical 标准冻结、`apps/web/src/routes.tsx`。
- `make check` 全局串行；任何子任务不得把自己的局部通过等价为全仓通过。
- 仅允许在用户批准的真实栈/硬件/训练环境中补做外部验收；本地替身、公开数据集集成测试、模拟训练、软件 Edge baseline 必须与真实证据分层标记。

## 6. 风险、回滚与下一步

### 主要风险

1. 过期 V6.1 文档的 `0086/1.40.0` 等快照被误当作当前实现。
2. parity `--strict` 通过被误读为所有契约差异已经消失。
3. 事件有消费者被误读为消费者已部署、可续租、可恢复和可观测。
4. 历史 TestClient/SQLite/Fake storage 证据被误读为真实部署、训练或硬件通过。

### 回滚

本 S0 仅新增文档和审计报告，不改业务代码、数据库、契约、生产配置或数据；回滚为删除本次新增的 V7.1 文档和两份审计报告，不影响运行系统。删除需用户明确批准，本轮不自动删除。

### 下一步单一动作

等待当前 `COVERAGE_FILE=/tmp/ddp-v71-baseline.coverage make check` 完成，记录逐步真实结果；若门禁全通过，按 `V71-M0-02` 先做契约差异归因表，再选择不触碰共享单点的首个代码切片。
