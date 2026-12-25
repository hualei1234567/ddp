# DDP V7.1 当前闭环与阻塞台账

> 核验时间：2026-12-25（Asia/Shanghai）
>
> 本台账以当前分支和现场只读证据为准。`VERIFIED` 只表示有可复现的软件/只读证据，不等于生产、硬件 Pilot、真实训练或最终收官验收通过。

## 1. 当前基线

| 项目 | 当前事实 | 状态 |
|---|---|---|
| 分支 / HEAD | `feat/v71-m3-02-provenance-binding` / `73be502a5be4f58729c8aa525980636d158d8de3` | VERIFIED |
| PR | [#216](https://github.com/hualei1234567/ddp/pull/216) | OPEN；未合并、未部署 |
| 本地工程门禁 | 最近一次完整 `make check` 通过，coverage 约 92%；后端/前端/契约/Agent/memory 门禁均有通过证据 | VERIFIED（软件门禁） |
| Git 工作区 | 业务代码无已跟踪 diff；`.codex/`、`.planning/`、`.vscode/`、`backend/.coverage` 为未跟踪用户/工作资产，未清理 | PARTIAL（交付前需人工决定是否纳入） |
| 迁移 | 0096/0097/0098 文件和测试已完成；未执行真实数据库 upgrade/downgrade | BLOCKED（需用户单独批准和隔离环境） |

## 2. 已闭环（软件侧）

| 项目 | 证据 | 结论 |
|---|---|---|
| 帧解析完整性 | 重复/缺口/非法值/非递增 timestamp 显式失败；目标测试 27 passed | VERIFIED |
| ProcessingArtifact 显式 Episode 绑定 | domain、ORM、repository、Application service、幂等/冲突/跨项目拒绝测试 | VERIFIED（未接生产 Worker） |
| STREAM provenance | `demo_index/source_ref/binding_status` 由真实处理阶段写入，禁止 RawAsset/顺序猜测 | VERIFIED（未接 Segmentation） |
| HDF5 完整帧读取 | 512 仅为分片大小；超 demo 数失败；timestamp/FPS/readiness 写入 provenance | VERIFIED（软件层） |
| FrameArtifactReader | 只消费显式 `episode_refs`，校验项目、类型、阶段、size/hash、NDJSON 和时间证据 | VERIFIED（独立服务） |
| FRAMES 分流规则 | 全量成功才生成 FRAMES；部分失败整批 fail-closed；无绑定保留 METADATA_ONLY | VERIFIED（单测/全量门禁） |
| ExportJob `loadable_scope` | 服务端快照、历史默认 `METADATA_ONLY`、0098 迁移及静态/迁移测试 | VERIFIED（未在真实 DB 执行） |

## 3. 代码/契约/Worker 未闭环

| ID | 当前状态 | 证据 | 解除条件 |
|---|---|---|---|
| C-01 Segmentation→Binding | BLOCKED | `StreamEpisodeBindingCoordinator` 已有，但尚未接入 Segmentation/Processing Worker；不能猜测 demo→Episode | 在 Pipeline 登记后取得稳定 artifact/provenance 和 Episode manifest，再以显式唯一匹配接线并补 E2E |
| C-02 Export Worker 真实组合根 | PARTIAL | `frame_export.py`/`export_execution.py`/`exports.py` 有分流实现和单测，但真实 StageArtifact、Storage、DB 组合未验收 | 在隔离 PG+对象存储中跑真实 Stage→Episode→DatasetItem→Export Worker |
| C-03 官方 Loader | BLOCKED | 当前只验证内部 parser/writer；无真实产物的官方 Loader 证据 | 提供隔离 Loader 环境和真实 FRAMES 样本，完成读取、shape、index、timestamp 对账 |
| C-04 契约 parity | PARTIAL | strict 通过但仍有已登记 accepted 差异（runtime-only/request/response/error code） | Owner 逐项归因：修复、声明或明确保留，不扩大 baseline |
| C-05 Worker 可靠性 | PARTIAL | 处理/质量/导出 lease/retry/DLQ 语义未统一；健康端点未覆盖全部依赖 | 统一 lease/retry/DLQ/heartbeat 事实并完成重复、超时、崩溃恢复和告警演练 |

## 4. 迁移/部署/对象存储未闭环

| ID | 当前状态 | 证据 | 解除条件 |
|---|---|---|---|
| O-01 真实迁移 | BLOCKED | 0096/0097/0098 仅文件/静态/测试证据；未运行 upgrade/downgrade | 用户批准后在隔离 PG/SQLite 兼容环境执行双向 roundtrip，生产迁移另行审批 |
| O-02 PG+MinIO Golden Path | BLOCKED | 当前门禁主要是本地测试；无当前真实栈导入→Worker→Episode→Export→回查证据 | 提供隔离真实栈、固定样本、bucket/prefix、hash 和清理范围，完成重复/失败恢复/Lineage 反查 |
| O-03 对象恢复/RPO/RTO | BLOCKED | DB 备份不包含 MinIO 全量恢复闭环；未做恢复演练 | 明确对象备份/版本/校验策略并执行可读性、hash、RPO/RTO 演练 |
| O-04 生产发布 | BLOCKED | PR #216 尚未合并；未部署；CI 后端检查当时仍 pending | CI 全绿、代码审查、迁移批准、部署窗口和回滚点齐备后再发布 |

## 5. G1 硬件现场状态（只读核验）

核验命令仅读取 SSH 主机信息、网络、监听端口、进程和 systemd 状态；没有发送控制命令、DDS 指令、复位/站立/运动指令，也没有启动/停止采集。

| 项目 | 只读事实 | 状态 |
|---|---|---|
| 主机 | `ubuntu`，Linux 5.10.104-tegra，aarch64；eth0=`192.168.123.164/24` | VERIFIED（只读） |
| 相关服务 | `unitree-g1-monitor.service`、`unitree-g1-wbc.service`、`unitree-g1-hmi-upload-chongqing.service` 均 active/running | VERIFIED（只读） |
| 采集/遥操进程 | `wbc_pico_teleop` 带 `--record`；`g1_monitor`、camera server、`hmi-auto-upload` 在运行 | VERIFIED（只读） |
| 数据活动 | `data/public` 可见近期 `.mcap` 与 `metadata.json` 文件；只读取文件时间/大小，不读取内容 | VERIFIED（只读） |
| 已完成采集元数据 | 已完成记录的 metadata 显示 `Unitree / G1`、设备序列号 `19545`、metadata version `1.0.0`、时长约 `100.899899245s`；只读取字段摘要 | VERIFIED（只读真实证据） |
| 现场安全边界 | 当前正在采集人员/场景，不能停止服务、重启、复位、接管、发 DDS、修改网络/配置 | HARD BLOCKER（安全） |
| 硬件 Pilot | 尚未执行站立/动作/遥操/标定/急停/安全员签字验收 | BLOCKED（必须现场批准） |
| 时钟与标定 | 设备序列号已从已完成 metadata 读到，但 metadata 未提供可验收的时钟同步、标定版本或安全签字字段 | BLOCKED |

## 6. GPU/模型/Badcase 未闭环

| ID | 当前状态 | 解除条件 |
|---|---|---|
| M-01 真实训练 | BLOCKED | 提供目标 GPU/训练平台、镜像/依赖、真实 FRAMES 数据、训练脚本和 checkpoint 存储；完成 forward/loss/optimizer/checkpoint reload 证据 |
| M-02 真实评测/推理 | BLOCKED | 提供真实模型权重、版本/hash、推理平台/配额/超时和可复现实验 |
| M-03 Badcase 回流 | PARTIAL | API/领域入口存在，但缺真实评测驱动的 Badcase→DataRequest→补数据/补标→新 Dataset→前后对比证据；需完成一条真实回流并冻结对比指标 |
| M-04 模型/数据发布 | BLOCKED | 训练、评测、数据血缘、许可证、模型/数据版本和回滚证据齐备；不得用 Mock/进程内替身升格 |

## 7. 当前发布判定

当前只能判定为：**软件收官候选（未发布）**。代码门禁和局部软件闭环已完成，但 C-01/C-02/C-03、O-01/O-02/O-03/O-04、G1 Pilot、M-01/M-02 仍未满足 V7.1 最终验收。现场正在采集时，硬件相关阻塞不能通过远程操作“强行闭环”。

## 8. 下一波安全可执行顺序

1. 等待 PR #216 后端 CI 完成并处理真实失败；不合并、不部署。
2. 在不连接现场控制面、不读取正在采集内容的隔离环境，完成 0096–0098 双库 migration roundtrip。
3. 在隔离 PG+MinIO 中接通并验收 Segmentation→Binding→Export Worker；全量绑定才允许 FRAMES。
4. 使用脱敏/授权的真实 MCAP/HDF5 样本做官方 Loader 对账；不得读取或影响当前正在采集的数据。
5. 由现场安全负责人安排停采窗口后，另行做时钟/标定/Pilot；当前窗口不做任何操控。
6. 获得 GPU/模型平台后再做真实训练和 Badcase 回流；在此之前保持 BLOCKED。
