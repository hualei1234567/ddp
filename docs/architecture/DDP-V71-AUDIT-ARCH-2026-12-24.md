# DDP-V71-AUDIT-ARCH：V7.1 系统架构与工程治理差距审计

> Task ID：`DDP-V71-AUDIT-ARCH`
> 审计日期：2026-12-24
> 审计性质：只读；未修改 ADR、契约、迁移、权限矩阵、路由、生产配置；未部署、未执行迁移。
> 角色：System Architect

## 1. 结论先行

当前仓库不是“基础能力缺失”，而是“多数底座已经存在，但跨层闭环还没有统一收口”。最需要先处理的不是再建新域，而是把既有 API、DB、事件、Worker、对象存储和观测设施纳入同一套可验证的运行契约。

首要差距按风险排序：

1. **P0：基线漂移与契约闭环不完整。** 当前实测 Alembic 为 `0095`、OpenAPI 为 `1.48.0`，但 V6.1 S0 文档仍记录 `0086/1.40.0`；parity 虽然 `--strict` 通过，仍报告 15 个运行时路由未进入生效契约、6 个请求模型和 52 个响应模型存在差异。
2. **P0：异步闭环只验证了“事件有消费者”，未统一验证“消费者已部署、租约不重入、失败可恢复、告警能定位”。** Outbox 静态自检通过，但不同 Worker 的租约、重试、失败收口语义并不统一；Webhook 还有独立队列表。
3. **P1：分层边界已经被应用层局部穿透。** `application` 直接导入 ORM Model、创建 SQLAlchemy 查询，并在 Webhook 用例中直接依赖 `httpx`/基础设施仓储，降低了替换存储、数据库和外部适配器的能力。
4. **P1：对象存储已接入真实 S3/MinIO，但 DB 事实与对象事实之间仍是补偿式一致性；备份 Worker 明确只备份 PostgreSQL，不包含 MinIO 对象复制/恢复闭环。**
5. **P1：可观测性已有 Prometheus、Alertmanager、OTel 和 Outbox 告警，但 `/health/dependencies` 当前只探 PostgreSQL，不能证明 Worker、MinIO、Redis 或队列消费链健康；OTel 默认关闭且未配 endpoint 时降级为不追踪。**

审计判断：**建议 V7.1 先做“治理收口波次”，再做低冲突的边界修复；暂不建议新增微服务、消息中间件或新的平行任务框架。**

## 2. 审计基线与证据口径

### 2.1 工作区状态

| 项 | 结果 | 证据 |
|---|---|---|
| 当前 HEAD | `9f61cf599196965926a6db6d7d47c17be7239782` | `git rev-parse HEAD` |
| 当前分支 | `fix/annotation-sample-set-pagination` | `git status --short --branch` |
| 未跟踪文件 | `.codex/**`、`.planning/**`、`.vscode/**`、`backend/.coverage` | `git status --short --untracked-files=all` |
| 处理方式 | 未修改上述用户工作区内容 | 本次仅新增本审计文档；审计期间另出现一个未跟踪 `docs/testing/DDP-V71-AUDIT-QA-...md`，未读取、未修改、未纳入结论 |

### 2.2 当前运行/构建事实

| 事实 | 状态 | 证据 |
|---|---|---|
| Alembic head/current | **VERIFIED：0095** | `cd backend && .venv/bin/alembic heads && .venv/bin/alembic current`，输出均为 `0095 (head)` |
| OpenAPI 版本 | **VERIFIED：1.48.0** | `packages/contracts/openapi.yaml:1-5` |
| Canonical Schema 生成物 | **VERIFIED** | `backend/.venv/bin/python scripts/export_canonical_schemas.py --check`：`Canonical JSON Schema 已同步（6 个文件）` |
| Outbox 静态注册 | **VERIFIED：7 个投递类事件** | `backend/.venv/bin/python scripts/check_outbox_events.py`：扫描 275 种事件，投递类 7 种，自检通过 |
| 处理 Worker 故障测试 | **VERIFIED** | `pytest backend/tests/workers/test_processing_worker.py backend/tests/workers/test_worker_fault_injection.py`：17 passed |
| 观测/健康 API 测试 | **VERIFIED** | `pytest backend/tests/api/test_metrics_api.py backend/tests/api/test_health_dependencies_api.py backend/tests/test_health.py`：23 passed |
| 全量 `make check` | **NOT RUN** | 本审计未执行全量闸口；不能据此声称全仓全绿 |
| 部署、迁移、生产数据 | **NOT RUN** | 任务非目标，未执行 |

### 2.3 历史文档不可直接作为当前状态

`docs/roadmap/v6.1/s0/V61_Current_Baseline.md:14-29` 仍记录迁移 head `0086`、OpenAPI `1.40.0`；同一文档 `:45-62` 把运行栈和视频链状态绑定在旧阶段。当前源码和命令已分别证明 head 为 `0095`、OpenAPI 为 `1.48.0`。因此 V6.1/next-stage 文档只能作为演进背景，不能作为 V7.1 当前实现证据。

## 3. 架构闭环矩阵

| 闭环 | 当前状态 | 已闭合部分 | 断点/风险 | 证据 |
|---|---|---|---|---|
| API → Application → Domain → Repository → DB | **PARTIAL** | API、Application、Domain、Infrastructure 目录存在；Domain 未发现 FastAPI/SQLAlchemy/boto3 直接导入 | Application 层有直接 ORM/Session 查询，绕过 Repository/Port；边界依赖无法统一替换 | `backend/app/application/processing/video_decode_stage.py:237-249,251-314`；`backend/app/application/ops/dispatch_queue.py:30-34,68-112`；`CLAUDE.md:30-35,94-96` |
| OpenAPI/Schema → Route → Pydantic → FE client | **PARTIAL** | `check_contract_parity.py --strict` 通过；无契约超前路径 | 实现超前 15 个操作；请求/响应字段差异仍有 6/52 个操作；生效契约与 runtime 不是单一事实 | `packages/contracts/parity-baseline.json:1-20`；实际 parity 命令输出；`backend/app/api/v1/atomic_skills.py:34-38`；`backend/app/api/v1/episode_time_sync.py:47-50` |
| DB migration → ORM → Repository → API | **PARTIAL** | 单 head；最新迁移链可读；多项目复合外键/检查约束较多 | 历史审计基线过期；Application 直接引用 ORM，迁移字段变化可能绕过仓储边界；需将迁移、ORM、API parity 放入同一验收矩阵 | `backend/migrations/versions/0095_annotation_record_frame_span.py:13-18`；`backend/app/application/processing/timestamp_normalize_stage.py:209-230` |
| 业务写入 → Audit/Outbox → Consumer → ACK/Retry/DLQ → Alert | **PARTIAL** | `record_change` 同事务写审计和 Outbox；7 类 dispatch 事件均有消费者、测试、文档登记 | 静态检查不覆盖服务是否部署、消费者是否持续存活、租约是否续期；Webhook 使用第二张队列表，未纳入同一事件契约/观测口径 | `backend/app/application/audit.py:87-149`；`scripts/check_outbox_events.py:37-50,344-413`；`backend/migrations/versions/0086_webhook_outbox.py:15-39` |
| HTTP/事件 → Worker → 领域状态 → 失败落库 → 可重试 | **PARTIAL** | 处理 Worker 有租约、失败收口和故障测试；质量 Worker 有 `RUNNING → FAILED` 设计 | 处理租约默认 900 秒无 heartbeat；质量租约固定 60 秒；导出队列只靠行锁，长任务没有统一租约；超时与实际运行时长没有测量闭环 | `backend/app/workers/processing.py:214-226,266-305`；`backend/app/core/config.py:264-267`；`backend/app/workers/quality.py:107-110,216-224`；`backend/app/workers/exports.py:99-176` |
| Raw → Canonical → Processed → Labeled → Dataset → Training | **PARTIAL** | RawAsset、Canonical v1.1、处理产物目录、标注记录、Dataset/Training evidence 均存在；Canonical 生成物有 CI 校验 | 数据标准文档仍是草案 `ddp.canonical/1.0.0-draft`；实现已写 `ddp.canonical/1.1.0` 并兼容 1.0；标准、实现、导出 Schema 的冻结状态不一致 | `docs/data-standards/Canonical草案.md:1-23`；`data-platform/ddp_data/canonical/v1.py:36-60`；`packages/contracts/schemas/canonical-v1/episode.v1.schema.json:17-22` |
| Raw/Processed 引用 → Object Storage → Playback/Export → Restore | **PARTIAL** | S3/MinIO 适配、multipart、预签名、流式读取、视频帧对象化和回读校验已实现 | DB 与对象存储不是同一事务；补偿仅在局部处理器实现；维护 Worker 明确不做 MinIO 全量镜像；对象生命周期/孤儿对象/恢复一致性无统一验收 | `backend/app/infrastructure/storage/s3.py:30-55,112-133,240-310`；`backend/app/infrastructure/processing/video_adapter.py:52-160`；`backend/app/workers/maintenance.py:1-20` |
| Project auth → ProjectScope → Resource filter → DB constraint → E2E | **PARTIAL（核心链路较强）** | `ProjectAccessService`、显式 `ROLE_PERMISSIONS`、`ProjectScope.ensure`、RBAC E2E 均存在 | “权限矩阵”没有独立治理文件；部分新路由/新资源需证明依赖显式使用；平台管理员绕过项目角色的特殊语义需持续审计 | `backend/app/domain/identity/models.py:33-74,111-149`；`backend/app/application/identity/access.py:18-46`；`apps/web/e2e/rbac.spec.ts:1-18,138-203` |
| Request ID/Logs/Metrics/Trace/Alert → 运维处置 | **PARTIAL** | request_id、Prometheus、Alertmanager、Outbox backlog/stale 告警、OTel middleware 已存在 | `/health` 只返回进程级 ok；`/health/dependencies` 当前只检查 PostgreSQL；MinIO/Redis/Worker/外部 Adapter 不在同一 readiness 判定；OTel 默认关闭 | `backend/app/main.py:499-510`；`backend/app/api/v1/health_dependencies_routes.py:1-25,57-117`；`backend/app/core/config.py:497-522`；`infra/monitoring/alerts.yml:31-73` |

## 4. 重点差距与架构判断

### A1. 基线与冻结物的“当前版本指针”缺失（P0）

历史报告记录的 head、契约版本和已交付能力与当前工作树不一致，容易导致下一阶段任务在旧版本上做重复审计或误判缺口。`packages/contracts/parity-baseline.json:12-20` 还明确保留了已知差异和已知缺陷，但 parity 通过并不等于所有差异都已解决。

建议：建立一份 V7.1 审计基线清单，至少包含 HEAD、migration head、OpenAPI version、Canonical schema version、Worker 清单、enabled profile、权限矩阵来源和最近一次真实验收命令；历史报告只保留“当时快照”标签。

### A2. 契约门禁存在“通过但闭环不完整”现象（P0）

实际命令输出为：契约 292 个路径、运行时 303 个路径；实现超前 15 个操作，请求体差异 6 个操作，响应体差异 52 个操作；错误码实现产生点 192 个，契约声明 237 个。脚本仍判定“无新增差异”，原因是差异已被 `parity-baseline.json` 接受或登记，而非差异全部消失。

明确风险：

- `atomic-skills`、`composite-skills`、`time-sync-report`、`training-runs/{id}/lineage` 等 runtime API 没有进入生效 OpenAPI；
- `POST /data-requirements` 的 `owner_id` 仍是“实现必填、契约非必填”的已知缺陷，客户端按契约省略会收到 422；
- 事件载荷、Webhook envelope、错误码注册表没有与 OpenAPI parity 同等级的 schema/producer/consumer 闭环。

建议先做“契约差异归因表”和“错误码可达性表”，再按破坏性/兼容性分类决定是补契约、放宽实现还是走新 ADR；不要直接把更多差异加入 accepted。

### A3. Application 层直接穿透 Infrastructure（P1）

当前 `application/processing/video_decode_stage.py` 直接导入 `MediaAssetModel`、使用 `Session.query`；`timestamp_normalize_stage.py` 直接导入 `RawAssetModel`/`VideoFrameModel` 并构造 SQL；`application/ops/dispatch_queue.py` 直接导入 `OutboxEvent`；`application/webhook/delivery.py` 直接导入 `httpx` 与 `SqlWebhookSubscriptionRepository`。这与 `CLAUDE.md:30-35`、`CLAUDE.md:94-96` 规定的 `api → application → domain ← infrastructure` 方向不一致。

建议按热点逐个抽取公开 Port/Query Service，不做一次性“大清理”：先处理视频处理输入解析、时间归一化和 Webhook delivery；每个切片必须保留现有测试和真实仓储实现，不新增平行 ORM。

### A4. 异步任务的可靠性是“局部强、全局不统一”（P0/P1）

Outbox 事件语义已经通过 ADR-0025 分为投递类/留痕类，且静态检查通过；但可靠性还缺三件事：

1. **租约合同不统一。** Processing 默认 900 秒；Quality 固定 60 秒；Export 没有对应 lease/renew 逻辑。处理流程还会按阶段提交，说明锁会释放，租约是必要的；但当前没有统一的“最大执行时间、续租、超时失败、重复执行保护”协议。
2. **部署合同不统一。** `docker-compose.yml` 已列出多个 Worker，但 `scripts/check_outbox_events.py` 只检查代码文件和测试，不检查 compose/profile 是否包含消费者，也不检查消费者健康。
3. **业务状态和事件状态需要成对验收。** 现有代码已经修复过“任务状态 FAILED 但事件重试”以及“事件死信但业务仍 PENDING”这类问题，说明这类跨表不变量是高频风险；V7.1 必须把它们变成通用验收模板，而不是每个 Worker 自己复制一套。

### A5. 对象存储闭环缺少“数据恢复”维度（P1）

S3 适配器本身具备真实 SDK、multipart、范围读取、流式读取、预签名和异常翻译；视频帧物化也有确定性 key、回读校验和异常补偿。但维护 Worker 的职责注释明确写明“**不做 MinIO 全量镜像**”。因此 PostgreSQL 备份成功不等于 Raw/Processed/Export 可恢复。

建议先不改表：定义对象存储恢复演练的最小 manifest（bucket/key/hash/size/content_type/owner/project/layer），用现有对象引用和 Hash 做抽样恢复；补齐“DB 有引用但对象缺失”“对象存在但 DB 无引用”“对象 Hash 不一致”三类只读扫描与处置报告。

### A6. 可观测性不能证明“整条链路可用”（P1）

当前 Prometheus 告警已经覆盖 Outbox backlog/stale，并有 `DdpBusinessMetricsMissing`；但依赖健康端点只检查数据库，不能回答 MinIO、Redis、Worker 进程、Webhook 出站或训练 Adapter 是否可用。`/health` 仍返回固定 `status: ok`，适合进程存活，不适合业务就绪。

建议分离三种语义：

- `liveness`：进程是否活着；
- `readiness`：API 自身依赖（DB/Redis/对象存储）是否满足启动服务；
- `worker-health`：每类 Worker 的最后心跳、当前消费类型、积压、死信、最近失败。

新增这些语义前先冻结字段和权限，不把所有 Worker 状态硬塞进现有业务 `/metrics`。

## 5. 共享文件与唯一 Owner

| 共享单点 | 当前事实 | 唯一 Owner | 其他角色边界 |
|---|---|---|---|
| `packages/contracts/**` | OpenAPI、JSON Schema、冻结基线、parity baseline | **System Architect** | BE/FE 只能提交契约草案或按已冻结契约实现；版本 bump、破坏性变更走 ADR |
| `backend/migrations/**` | Alembic 线性迁移，当前 head `0095` | **System Architect** | BE 提供迁移需求与升级/回滚证据；不得并行创建同一 head 的迁移 |
| 权限矩阵 | 实际权威实现目前分散在 `backend/app/domain/identity/models.py:33-74` 与 API dependencies | **System Architect** | BE/FE 不得自行新增角色/动作；路由只声明依赖，前端只消费 `allowed_actions` |
| 事件契约/Outbox 语义 | `docs/architecture/outbox事件语义界定-v1.0.md`、`scripts/check_outbox_events.py`、各域事件常量 | **System Architect** | 域实现者可新增事件草案，但必须登记 producer/consumer/schema/失败语义 |
| `backend/app/core/security.py` | AGENTS 明列为共享文件，但当前工作树未找到该文件；认证实现实际在 `backend/app/api/v1/auth_dependencies.py` 与 `backend/app/infrastructure/auth/**` | **System Architect** | 先校正治理指针，再允许安全边界变更 |
| `apps/web/src/routes.tsx` | 前端导航/路由聚合共享文件 | **UX Designer + Frontend Engineer 单次指定 Owner** | 其他 FE 任务不得并行改动；新增页面先提交路由变更清单 |
| 数据标准 `docs/data-standards/**` | Canonical 标准尚未冻结 | **System Architect** | Data/BE 只能基于冻结版本实现；不得把实现字段默认为标准已批准 |

## 6. 可并行与必须串行

### 6.1 可并行（不触碰共享契约/迁移/权限/路由）

| 任务卡 | 允许目录 | 依赖 | 产出 |
|---|---|---|---|
| V71-ARCH-01 当前基线与证据清单 | `docs/architecture/**` | 无 | HEAD/迁移/契约/Canonical/Worker/观测版本快照 |
| V71-ARCH-02 事件与 Worker 运行矩阵 | `docs/architecture/**` | ARCH-01 | producer、event_type、consumer、compose service、retry/DLQ、alert |
| V71-BE-01 Application 边界切片 | `backend/app/application/**`、对应 tests | ARCH-01 | 先抽 `video_decode`、`timestamp_normalize`、`webhook delivery` 的 Port；不改 API/DB |
| V71-QA-01 异步不变量测试补齐 | `backend/tests/workers/**`、`backend/tests/integration/**` | ARCH-02 | lease 超时、重复投递、状态/事件成对收口、死信可定位 |
| V71-OPS-01 对象存储一致性只读扫描 | `docs/architecture/**`、`scripts/ops/**`（实现团队） | ARCH-01 | DB 引用/对象存在/Hash/项目归属/分层报告；默认 dry-run |
| V71-OBS-01 观测缺口与告警映射 | `docs/architecture/**`、`infra/monitoring/**`（实现团队） | ARCH-02 | worker health、queue、storage、adapter 的指标/告警字段草案 |

并行前提：每个 worktree 预分配；`make check` 全局串行；不得同时触碰共享迁移号、契约版本、权限矩阵和 `routes.tsx`。

### 6.2 必须串行

1. **Canonical/数据标准冻结 → Schema 生成物 → 下游导出/前端类型。** 先定字段、版本、缺失值和时间/单位语义，再生成 Schema，最后接消费方。
2. **API/事件契约版本 → 后端实现 → 前端接入。** 破坏性变更先 ADR；同一个契约版本只允许一个 bump Owner。
3. **DB 设计 → Alembic migration → ORM/repository → application/API。** 迁移链和 down_revision 必须串行；先通过 PG/SQLite 升降级，再允许上层接线。
4. **权限矩阵 → API dependencies → 资源过滤/复合外键 → E2E。** 角色和动作不可由各业务域并行发明。
5. **Outbox 事件分类 → consumer → compose/profile → alert/runbook。** 不能只加事件常量或只加 Worker 文件。
6. **`apps/web/src/routes.tsx` 路由聚合。** 页面可并行开发，但路由挂载必须由单一 Owner 依次合并。

## 7. 推荐 V7.1 首批实施波次

### Wave 0：架构基线收口（建议先行，低冲突）

只改 `docs/architecture/**`，不改代码、契约、迁移。

- 产出当前版本指针：`0095 / OpenAPI 1.48.0 / Canonical 1.1.0 / 10 个 Worker 服务 / 7 个 dispatch 事件`；
- 建立 API/Schema 差异表：将 accepted、known defect、runtime-only route 分开；
- 建立事件—消费者—部署—告警矩阵，独立标记 `outbox_events` 与 `webhook_outbox`；
- 建立权限唯一来源说明，纠正 AGENTS 对不存在 `backend/app/core/security.py` 的指针；
- 将 V6.1/next-stage 历史报告标成快照，不再作为现状证据。

### Wave 1：不改外部契约的运行可靠性切片

允许 BE/QA/OPS 并行，禁止改 `packages/contracts/**`、`backend/migrations/**`、权限矩阵和前端共享路由。

1. **Application 边界切片**：先移除三个高风险直接 ORM/SDK 依赖，保留现有 Port/Repository 实现和测试。
2. **Worker 可靠性切片**：统一 lease/retry/DLQ 记录字段和日志口径；至少覆盖处理、质检、导出三类长任务的超时/重复投递测试。是否需要 heartbeat 必须由真实耗时分布决定，不做未测量承诺。
3. **对象存储恢复切片**：补只读一致性扫描和抽样恢复演练，先不引入新表；明确 DB backup 与对象 backup 的 RPO/RTO 证据边界。
4. **观测切片**：补 Worker 进程/队列/对象存储的健康字段与告警映射；不把 `status=ok` 的 `/health` 改成隐式业务就绪。

### Wave 2：契约/Schema/权限串行收口

由 System Architect 单线程协调：

- 先处理 15 个 runtime-only route 的纳入/废弃决定；
- 再处理请求/响应差异，优先修复 `owner_id` 这种客户端可触发 422 的缺陷方向；
- 冻结事件 envelope 与错误码 registry，增加 producer/consumer 可达性校验；
- 冻结 Canonical 数据标准状态与版本策略；
- 若需要迁移，再单独排迁移号、升级/回滚和跨库验证。

## 8. 首批验收闸口

每个实施切片至少通过以下闸口，未执行项不得标记完成：

| Gate | 通过条件 |
|---|---|
| G0 现状 | 任务卡引用当前 HEAD、迁移 head、契约版本；不得引用过期 V6.1 snapshot 作为当前证据 |
| G1 边界 | `domain` 不依赖 Web/ORM/SDK；Application 不直接访问 ORM Model，或任务卡明确列出剩余债务 |
| G2 契约 | parity strict、Schema 生成物 check、事件 producer/consumer/schema/错误码可达性均有命令结果 |
| G3 DB | 若涉及迁移，PG 与 SQLite 均 upgrade/downgrade/upgrade；单 head；回滚路径已验证 |
| G4 异步 | 正常、重复、超时、进程崩溃后重投、达到上限死信、业务状态与事件状态一致性均有测试 |
| G5 对象 | 写入回读 Hash、对象缺失、DB 引用孤儿、补偿删除/保留策略、恢复抽样均有证据 |
| G6 权限 | 允许、越权、跨项目、直接 API 请求、平台管理员特殊语义均有成对测试 |
| G7 观测 | 关键失败可由 request_id/event_id/run_id 定位；指标不输出假零值；告警有演练证据 |
| G8 交付 | `make check` 真实执行并记录；未验证范围、风险、回滚点和共享文件 Owner 明确 |

## 9. 回滚与风险边界

- 本次审计没有代码/契约/迁移/生产数据变更，审计文档删除即可回滚；不需要数据恢复。
- Wave 1 优先选择 Port 抽取、测试、只读扫描和观测映射，回滚点为单个 commit，不触碰数据库结构。
- 任何新增迁移、契约版本 bump、权限动作、路由挂载或外部投递开关均不得在并行波次中隐式带入。
- 真机、GPU、外部训练平台和公网部署仍以实际资源与演练结果为准；不能把历史报告中的“已部署/已验证”当作当前运行态证明。
