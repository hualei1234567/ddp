# 记忆索引（自动生成，勿手改）

> 本文件由 `python3 scripts/build_memory_index.py` 生成。
> 手改会被 `scripts/check_memory.py` 判为漂移并让 CI 失败。
> 新增/修改记忆请改卡片文件，然后重新生成本索引。

**总计 64 张卡片**：DRAFT 0 / ACTIVE 64 / SUPERSEDED 0 / DEPRECATED 0

其中 **ACTIVE 64 张**（只有 ACTIVE 可被当作约束引用）。

---

## REQ · 需求与验收口径（1）

| ID | 标题 | 状态 | 复发 | tags |
|---|---|---|---|---|
| [MEM-REQ-001](requirements/MEM-REQ-001-metadata-only-not-training-ready.md) | METADATA_ONLY 不等于训练就绪，状态必须分层 | ACTIVE | 1 | `claim-boundary`, `frame-level`, `lerobot`, `metadata-only`, `status`, `training-ready` |

## DEC · 决策（2）

| ID | 标题 | 状态 | 复发 | tags |
|---|---|---|---|---|
| [MEM-DEC-001](decisions/MEM-DEC-001-adapter-capability-levels.md) | Adapter 能力分级用独立枚举，不改现有五值枚举 | ACTIVE | 1 | `adapter`, `adr`, `capability`, `enum`, `format`, `level` |
| [MEM-DEC-002](decisions/MEM-DEC-002-preference-pair-as-json-value.md) | 偏好对比标注用 JSON 约定值而非新增标签类型 | ACTIVE | 1 | `dpo`, `json-label`, `pairwise`, `position-bias`, `preference`, `schema` |

## SOP · 标准操作流程（4）

| ID | 标题 | 状态 | 复发 | tags |
|---|---|---|---|---|
| [MEM-SOP-001](sop/MEM-SOP-001-real-sample-admission.md) | 真实样本准入检查清单（GATE-0） | ACTIVE | 1 | `fixture`, `gate`, `golden-path`, `hdf5`, `sample`, `sha256`, `sop` |
| [MEM-SOP-002](sop/MEM-SOP-002-parallel-agent-development.md) | 并行智能体开发 SOP：worktree 隔离 + 资源预分配 + check.sh 串行 | ACTIVE | 1 | `check-lock`, `migration-number`, `parallel`, `resource-preallocation`, `sop`, `version-bump`, `worktree` |
| [MEM-SOP-003](sop/MEM-SOP-003-subagent-parallel-collaboration.md) | 子代理并行开发协作模式：迁移号独占 + 契约策略 + 禁改共享文件 + 坑点统一入库 + check.sh 全局串行 | ACTIVE | 1 | `check-lock`, `contract-strategy`, `migration-number`, `parallel`, `resource-preallocation`, `sop`, `subagent` |
| [MEM-SOP-004](sop/MEM-SOP-004-semgrep-sast-suppression.md) | Semgrep SAST 接入与误报基线的正确姿势 | ACTIVE | 1 | `baseline`, `ci`, `false-positive`, `nosemgrep`, `sast`, `semgrep`, `sql-injection`, `ssrf` |

## INC · 事故与缺陷复盘（51）

| ID | 标题 | 状态 | 复发 | tags |
|---|---|---|---|---|
| [MEM-INC-001](incidents/MEM-INC-001-update-branch-missing-integrity-error.md) | 仓储 UPDATE 分支漏捕获 IntegrityError 导致无限重试 | ACTIVE | 1 | `integrity-error`, `outbox`, `raw_asset`, `retry`, `savepoint`, `unique-index`, `worker` |
| [MEM-INC-002](incidents/MEM-INC-002-rpo-anchor-nonexistent-column.md) | RPO 锚点引用不存在的列，备份校验形同虚设 | ACTIVE | 1 | `backup-restore`, `column-name`, `drill`, `rpo`, `silent-failure`, `sql` |
| [MEM-INC-003](incidents/MEM-INC-003-outbox-dispatch-status-constraint.md) | 只改 status 不改 dispatch，撞 outbox 一致性约束 | ACTIVE | 1 | `check-constraint`, `dispatch`, `migration`, `outbox`, `postgres`, `status` |
| [MEM-INC-004](incidents/MEM-INC-004-synthetic-container-as-real-sample.md) | 合成容器头被当成真实样本 | ACTIVE | 1 | `fixture`, `golden-path`, `hdf5`, `mcap`, `parquet`, `sample`, `sha256`, `synthetic` |
| [MEM-INC-005](incidents/MEM-INC-005-hardcoded-test-count-in-ci.md) | CI 里写死测试计数，新增用例就红 | ACTIVE | **2** | `assertion`, `ci`, `e2e`, `flaky`, `golden`, `magic-number` |
| [MEM-INC-006](incidents/MEM-INC-006-contract-constraint-no-producer.md) | 契约/DB 约束/代码三者脱节：UPLOADED_BY 边无生产者 | ACTIVE | 1 | `contract`, `db-constraint`, `dead-code`, `lineage`, `projection`, `session` |
| [MEM-INC-007](incidents/MEM-INC-007-lineage-limit-breach.md) | 血缘 limit 被投影边吃穿，返回条数超过上限 | ACTIVE | 1 | `budget`, `limit`, `lineage`, `pagination`, `projection`, `recursion` |
| [MEM-INC-008](incidents/MEM-INC-008-nanosecond-precision-in-json.md) | 纳秒时间戳经 JSON 传输会静默丢精度 | ACTIVE | 1 | `2^53`, `bigint`, `contract`, `json`, `nanosecond`, `precision`, `timestamp` |
| [MEM-INC-009](incidents/MEM-INC-009-parallel-check-contention.md) | 多个 check.sh 并发跑同一 PostgreSQL 会互相污染 | ACTIVE | **3** | `flaky`, `minio`, `parallel`, `postgres`, `test-contention`, `time-sensitive`, `worktree` |
| [MEM-INC-010](incidents/MEM-INC-010-payload-length-vs-shape.md) | 区分「实际读取行数」与「数据集总行数」 | ACTIVE | 1 | `chunked-read`, `data-fabrication`, `hdf5`, `off-by-n`, `shape`, `slice` |
| [MEM-INC-011](incidents/MEM-INC-011-pipeline-version-conflict.md) | 绕过用例直接建 Run 会导致 Pipeline 版本冲突 | ACTIVE | 1 | `boundary`, `bypass`, `optimistic-lock`, `pipeline`, `processing-run`, `version-conflict` |
| [MEM-INC-012](incidents/MEM-INC-012-enum-multi-table-check-constraints.md) | 新增阶段与产物枚举值必须同步全部相关表的 CHECK 约束 | ACTIVE | 1 | `check-constraint`, `enum`, `migration`, `postgres`, `processing-run`, `stage`, `stream-extraction` |
| [MEM-INC-013](incidents/MEM-INC-013-alembic-pg-sqlite-constraint-pitfalls.md) | PostgreSQL 与 SQLite 双库迁移的 Schema 限定、同名约束与冒号绑定陷阱 | ACTIVE | 1 | `alembic`, `check-constraint`, `dialect`, `migration`, `postgres`, `schema`, `sqlalchemy`, `sqlite` |
| [MEM-INC-014](incidents/MEM-INC-014-canonical-per-entity-version-slicing.md) | Canonical 多版本演进必须按「实体 × 版本」双向裁剪字段表并重导出 Schema | ACTIVE | 1 | `backward-compatibility`, `canonical`, `deserialization`, `json-schema`, `schema-evolution`, `serialization`, `v1.1` |
| [MEM-INC-015](incidents/MEM-INC-015-contract-version-parallel-bump-conflict.md) | 并行 PR 各自 bump 契约版本必然冲突，version 是共享单点 | ACTIVE | 1 | `api-contract`, `merge-conflict`, `openapi`, `parallel-pr`, `resource-preallocation`, `single-point`, `version-bump` |
| [MEM-INC-016](incidents/MEM-INC-016-contract-parity-strict-red.md) | 契约门禁强制 parity：契约超前于 API 实现会被 `--strict` 判红，契约与实现必须同批交付 | ACTIVE | **2** | `api-contract`, `ci-gate`, `contract-first`, `parity`, `strict-mode` |
| [MEM-INC-017](incidents/MEM-INC-017-redocly-path-parameter-traps.md) | Redocly 路径参数三坑：动态段必须显式声明、组件必须落进 parameters: 段、fragment 内 $ref 相对解析 | ACTIVE | 1 | `api-contract`, `openapi`, `redocly`, `ref-resolution`, `swagger-lint`, `yaml` |
| [MEM-INC-018](incidents/MEM-INC-018-parallel-pr-migration-chain-conflict.md) | 多 PR 同 base 迁移链冲突：三个 PR 的 down_revision 都写同一个号 → 双 head，处置=串行合并+重排 | ACTIVE | 1 | `alembic`, `down-revision`, `merge-conflict`, `migration-chain`, `multiple-heads`, `parallel-pr`, `sqlite` |
| [MEM-INC-019](incidents/MEM-INC-019-sqlalchemy-duplicate-model-class-name.md) | SQLAlchemy 模型类名全局唯一：pytest filterwarnings=["error"] 把重复类名告警升级为硬错误 | ACTIVE | 1 | `alembic`, `filterwarnings`, `model-naming`, `pytest`, `sawarning`, `sqlalchemy` |
| [MEM-INC-020](incidents/MEM-INC-020-sqlite-batch-cross-table-trigger.md) | SQLite batch 重建撞跨表触发器：被引用表 batch 改名瞬间触发器报 no such table，处置=drop→改表→重装 | ACTIVE | **2** | `0041`, `0052`, `alembic`, `batch-alter-table`, `guard-triggers`, `sqlite`, `trigger-rename` |
| [MEM-INC-021](incidents/MEM-INC-021-jsonb-readback-and-decimal-money.md) | JSONB 回读类型不宽容 + Decimal 金额纪律：JSON 字段读回是 ISO 字符串、金额全程 Decimal 量化 4 位小数对外输出字符串 | ACTIVE | **2** | `datetime`, `decimal`, `jsonb`, `precision`, `serialization`, `type-coercion` |
| [MEM-INC-022](incidents/MEM-INC-022-sqlite-naive-datetime-readback.md) | SQLite 读库 datetime 是 naive，领域层要求 aware——在仓储边界补 UTC，不放宽领域校验 | ACTIVE | **2** | `domain-invariant`, `naive-datetime`, `repository-boundary`, `sqlite`, `timezone` |
| [MEM-INC-023](incidents/MEM-INC-023-unique-key-rejection-rows.md) | 唯一键表的"拒绝类判决"不能落库——重复跳过/限流写入会撞自身唯一键 | ACTIVE | 1 | `409`, `idempotency`, `unique-constraint`, `webhook`, `write-amplification` |
| [MEM-INC-024](incidents/MEM-INC-024-nplus1-query-count-guard.md) | 列表 N+1 用"查询次数不随页大小变化"的断言守护，而不是靠压测 | ACTIVE | 1 | `n-plus-1`, `performance-regression`, `query-count`, `sqlalchemy-events` |
| [MEM-INC-025](incidents/MEM-INC-025-lock-platform-marker-greenlet.md) | macOS 上生成的 pip lock 在 Linux CI 因 greenlet 平台标记直接红 | ACTIVE | 1 | `ci`, `dependency-lock`, `greenlet`, `hash-checking`, `pip-compile`, `platform-marker`, `sbom` |
| [MEM-INC-026](incidents/MEM-INC-026-sqlalchemy-flush-ordering-fk.md) | SQLAlchemy 批量插入时父行必须先显式 flush——依赖排序不可靠，子行 FK 检查会失败 | ACTIVE | 1 | `composite-fk`, `flush-ordering`, `foreign-key`, `sqlalchemy`, `test-seeding` |
| [MEM-INC-027](incidents/MEM-INC-027-webhook-outbound-wiring-and-ssrf.md) | 「有能力无接线」是比「缺能力」更隐蔽的缺口——Webhook 投递用例曾无任何生产调用点 | ACTIVE | 1 | `audit-gap`, `capability-wiring`, `dead-code`, `idempotency`, `outbox`, `webhook` |
| [MEM-INC-028](incidents/MEM-INC-028-webhook-ssrf-guard-local-exception.md) | 出站 URL 守卫默认拒绝回环地址——本地联调必须走独立开关，不能削弱守卫 | ACTIVE | 1 | `least-privilege`, `local-dev-exception`, `outbound`, `ssrf`, `url-guard` |
| [MEM-INC-029](incidents/MEM-INC-029-http-header-case-and-sqlite-naive-datetime.md) | 断言 Webhook 投递时踩到的两个隐性事实：HTTP 头名大小写不敏感、SQLite 读回 datetime 无时区 | ACTIVE | 1 | `e2e-test`, `http-header-case`, `naive-datetime`, `seed-data`, `sqlite`, `webhook` |
| [MEM-INC-030](incidents/MEM-INC-030-ci-security-job-minimal-deps.md) | CI 的 security job 只装 pytest/pip-audit/pyyaml——`scripts/` 下测试文件不得顶层 import 数据库驱动 | ACTIVE | 1 | `ci-environment`, `lazy-import`, `local-green-vs-ci-green`, `minimal-deps`, `scripts-tests` |
| [MEM-INC-031](incidents/MEM-INC-031-edge-agent-upload-version-drift.md) | Edge Agent 分片完成未刷新 UploadSession.version 必撞 409 且 403 预签名过期未重签 | ACTIVE | 1 | `403`, `409`, `edge-agent`, `fake-drift`, `if-match`, `optimistic-lock`, `presigned-url`, `version-conflict` |
| [MEM-INC-032](incidents/MEM-INC-032-sys-modules-app-namespace-collision.md) | 同进程脚本测试加载 services/alert-receiver/app 后未还原 sys.modules["app"] 导致 backend/app 导入失败 | ACTIVE | 1 | `alert-receiver`, `app-package`, `namespace-collision`, `pytest`, `scripts-tests`, `sys-modules` |
| [MEM-INC-033](incidents/MEM-INC-033-processing-run-input-refs-drift.md) | 处理器读 `run.input_asset_ids` 而 `ProcessingRun` 只有 `input_refs`——隐性契约断裂让阶段永远静默跳过 | ACTIVE | 1 | `contract-drift`, `integration-test`, `processing-pipeline`, `silent-skip`, `timestamp-normalize`, `video-chain` |
| [MEM-INC-034](incidents/MEM-INC-034-ruff-format-check-in-ci.md) | CI 的 `ruff` 步骤含 `ruff format --check`——本地只跑 `ruff check` 会让 PR 在 44 秒内直接红 | ACTIVE | 1 | `ci`, `false-failure`, `formatting`, `preflight`, `ruff` |
| [MEM-INC-035](incidents/MEM-INC-035-contract-version-bump-on-rebase.md) | 并行 PR 的契约版本号在变基时被主线覆盖——必须变基后在最新 main 上重新提升 | ACTIVE | **2** | `contracts`, `openapi`, `rebase`, `silent-loss`, `version-bump` |
| [MEM-INC-036](incidents/MEM-INC-036-leftover-branch-unmerged-asset.md) | 遗留 worktree 里的资产「看起来已合并」——必须 diff 分支而不是靠文件名推断 | ACTIVE | 1 | `branch-audit`, `git`, `unmerged-asset`, `verification`, `worktree-cleanup` |
| [MEM-INC-037](incidents/MEM-INC-037-orm-insert-breaks-old-revision-tests.md) | ORM 新增可空列会打爆旧版本迁移测试 | ACTIVE | 1 | `ORM`, `alembic`, `sqlalchemy`, `迁移测试` |
| [MEM-INC-038](incidents/MEM-INC-038-revoke-then-raise-needs-commit.md) | "先吊销再抛错"必须显式 commit，否则回滚等于没做 | ACTIVE | 1 | `事务`, `刷新令牌`, `安全`, `认证` |
| [MEM-INC-039](incidents/MEM-INC-039-me-shape-drift-breaks-login-gate.md) | `/me` 少一个字段就让登录闸门判定「未登录」 | ACTIVE | 1 | `auth`, `contract-drift`, `e2e`, `frontend-parser` |
| [MEM-INC-040](incidents/MEM-INC-040-export-frame-asset-id-type-mismatch.md) | 领域层 `FrameLocator.asset_id` 是字符串，与条目里的 UUID 比较永远不相等 | ACTIVE | 1 | `domain-boundary`, `export`, `silent-failure`, `type-mismatch`, `uuid` |
| [MEM-INC-041](incidents/MEM-INC-041-naive-datetime-window-never-matches.md) | 时间窗聚合用 naive datetime，SQLite 上永远查不到数据 | ACTIVE | 1 | `datetime`, `silent-zero`, `sql-window`, `sqlite`, `timezone` |
| [MEM-INC-042](incidents/MEM-INC-042-test-client-missing-storage-double.md) | 测试没注入对象存储替身，用例打到真实 S3 后报「存储不可用」 | ACTIVE | 1 | `ci-only-failure`, `dependency-injection`, `false-negative`, `object-storage`, `testing` |
| [MEM-INC-043](incidents/MEM-INC-043-env-var-name-typo-silently-ignored.md) | 环境变量名写错导致「无法注册」，且 TestClient 全绿掩盖了它 | ACTIVE | 1 | `cors`, `csp`, `deployment`, `dns`, `env-var`, `false-negative`, `launchd`, `silent-failure` |
| [MEM-INC-044](incidents/MEM-INC-044-make-check-env-and-python312.md) | 本地 make check 受环境污染与 Python 3.12 弃用告警影响 | ACTIVE | 1 | `botocore`, `environment-isolation`, `make-check`, `pytest`, `python312`, `sqlite`, `warning` |
| [MEM-INC-045](incidents/MEM-INC-045-memory-nebula-service-id.md) | 记忆星云上游服务标识漂移导致探活与同步被误判离线 | ACTIVE | 1 | `healthcheck`, `launchd`, `local-service`, `memory-nebula`, `service-id`, `sync` |
| [MEM-INC-046](incidents/MEM-INC-046-timeline-frame-boundary-overlap.md) | 时间轴秒级取整与帧显示语义造成 60/60 假重叠 | ACTIVE | 1 | `annotation`, `frame-boundary`, `frontend`, `multiview`, `overlap`, `timeline` |
| [MEM-INC-047](incidents/MEM-INC-047-video-frame-replay-idempotency.md) | VIDEO_DECODE 重试必须复用已落库帧索引 | ACTIVE | 1 | `idempotency`, `processing-pipeline`, `retry`, `unique-constraint`, `video-decode`, `video-frames` |
| [MEM-INC-048](incidents/MEM-INC-048-processing-step-log-length-overflow.md) | 阶段失败日志前缀可能突破步骤列长度 | ACTIVE | 1 | `error-handling`, `failure-closure`, `log-length`, `processing-pipeline`, `worker` |
| [MEM-INC-049](incidents/MEM-INC-049-model-callback-atomicity.md) | 模型回调建议登记必须与任务完成共用事务 | ACTIVE | 1 | `ai-suggestion`, `callback`, `idempotency`, `modelops`, `outbox`, `transaction` |
| [MEM-INC-050](incidents/MEM-INC-050-video-frame-output-reference.md) | 处理阶段不得声明未写入对象存储的帧索引产物 | ACTIVE | 1 | `artifact`, `lineage`, `output-ref`, `processing-pipeline`, `video-decode`, `video-frames` |
| [MEM-INC-051](incidents/MEM-INC-051-hf-ingest-metadata-key-drift.md) | HF 导入元数据键名漂移会把真实多视角 Episode 卡在 PENDING | ACTIVE | 1 | `episode-readiness`, `huggingface`, `le-robot`, `metadata-contract`, `multiview`, `raw-assets`, `video-range` |

## CHG · 变更记录（4）

| ID | 标题 | 状态 | 复发 | tags |
|---|---|---|---|---|
| [MEM-CHG-001](changes/MEM-CHG-001-outbox-history-backfill.md) | 迁移 0072 归正 outbox 历史留痕行 | ACTIVE | 1 | `backfill`, `data-fix`, `migration`, `outbox`, `pending`, `recorded` |
| [MEM-CHG-002](changes/MEM-CHG-002-lerobot-env-state-key.md) | LeRobot 导出必须同时写 `observation.environment_state`——官方策略只认 ENV 键，只写 `observation.state` 会拒绝训练 | ACTIVE | 1 | `env-state`, `export`, `feature-naming`, `lerobot`, `training-gate`, `v21` |
| [MEM-CHG-003](changes/MEM-CHG-003-lerobot-nested-vector-columns.md) | 官方 LeRobot 策略消费的是**嵌套向量列**，只有扁平 `observation.state[0..N]` 列会 KeyError | ACTIVE | 1 | `act-policy`, `lerobot`, `nested-columns`, `parquet`, `training-gate` |
| [MEM-CHG-004](changes/MEM-CHG-004-lerobot-stats-count-shape.md) | LeRobot stats 的 `count` 必须是 shape `(1,)`——0 维标量与错误序列化都会被 aggregate_stats 拒绝 | ACTIVE | 1 | `aggregate-stats`, `count-shape`, `jsonl`, `lerobot`, `stats`, `training-gate` |

## OPS · 运维参数与门禁（2）

| ID | 标题 | 状态 | 复发 | tags |
|---|---|---|---|---|
| [MEM-OPS-001](ops/MEM-OPS-001-backup-restore-invariants.md) | 备份恢复演练的 7 个不变量与 RPO/RTO 基线 | ACTIVE | 1 | `backup`, `drill`, `invariant`, `minio`, `postgres`, `restore`, `rpo`, `rto`, `spool` |
| [MEM-OPS-002](ops/MEM-OPS-002-table-growth-partition-thresholds.md) | 小表当前不需要分区；n_live_tup 因 PG 容器重启而不可信 | ACTIVE | 1 | `archive`, `audit_logs`, `container_restart`, `maintenance`, `outbox`, `partitioning`, `pg_stat`, `postgres`, `readiness`, `retention`, `table_growth`, `threshold` |

---

## 复发的坑（recurrence > 1）

> 复发说明「记住」没生效，应升级为更强的自动化约束。

| ID | 标题 | 复发 | 现有 check |
|---|---|---|---|
| [MEM-INC-009](incidents/MEM-INC-009-parallel-check-contention.md) | 多个 check.sh 并发跑同一 PostgreSQL 会互相污染 | **3** | `无（流程性约束，无法自动化断言；靠并发执行策略规避）` |
| [MEM-INC-005](incidents/MEM-INC-005-hardcoded-test-count-in-ci.md) | CI 里写死测试计数，新增用例就红 | **2** | `.github/workflows/ci.yml`（E2E job 的 passed/skipped 断言处）+ `backend/tests/unit/test_error_mapping_no_leak.py` |
| [MEM-INC-016](incidents/MEM-INC-016-contract-parity-strict-red.md) | 契约门禁强制 parity：契约超前于 API 实现会被 `--strict` 判红，契约与实现必须同批交付 | **2** | `scripts/check_contract_parity.py` |
| [MEM-INC-020](incidents/MEM-INC-020-sqlite-batch-cross-table-trigger.md) | SQLite batch 重建撞跨表触发器：被引用表 batch 改名瞬间触发器报 no such table，处置=drop→改表→重装 | **2** | `backend/migrations/versions/0041_collection_asset_state_guards.py + backend/migrations/versions/0052_calibration_profile_supersedes_and_guards.py` |
| [MEM-INC-021](incidents/MEM-INC-021-jsonb-readback-and-decimal-money.md) | JSONB 回读类型不宽容 + Decimal 金额纪律：JSON 字段读回是 ISO 字符串、金额全程 Decimal 量化 4 位小数对外输出字符串 | **2** | `backend/app/domain/annotation/prm_step.py` |
| [MEM-INC-022](incidents/MEM-INC-022-sqlite-naive-datetime-readback.md) | SQLite 读库 datetime 是 naive，领域层要求 aware——在仓储边界补 UTC，不放宽领域校验 | **2** | `backend/app/infrastructure/repositories/annotation_backflow.py` |
| [MEM-INC-035](incidents/MEM-INC-035-contract-version-bump-on-rebase.md) | 并行 PR 的契约版本号在变基时被主线覆盖——必须变基后在最新 main 上重新提升 | **2** | `packages/contracts/openapi.yaml`（`info.version` 与第二处 version 声明）` |

---

## 非 ACTIVE（不可作为现行约束）

无。

---

## 按 tag 检索（跨类型）

- `0041`：MEM-INC-020
- `0052`：MEM-INC-020
- `2^53`：MEM-INC-008
- `403`：MEM-INC-031
- `409`：MEM-INC-023, MEM-INC-031
- `ORM`：MEM-INC-037
- `act-policy`：MEM-CHG-003
- `adapter`：MEM-DEC-001
- `adr`：MEM-DEC-001
- `aggregate-stats`：MEM-CHG-004
- `ai-suggestion`：MEM-INC-049
- `alembic`：MEM-INC-013, MEM-INC-018, MEM-INC-019, MEM-INC-020, MEM-INC-037
- `alert-receiver`：MEM-INC-032
- `annotation`：MEM-INC-046
- `api-contract`：MEM-INC-015, MEM-INC-016, MEM-INC-017
- `app-package`：MEM-INC-032
- `archive`：MEM-OPS-002
- `artifact`：MEM-INC-050
- `assertion`：MEM-INC-005
- `audit-gap`：MEM-INC-027
- `audit_logs`：MEM-OPS-002
- `auth`：MEM-INC-039
- `backfill`：MEM-CHG-001
- `backup`：MEM-OPS-001
- `backup-restore`：MEM-INC-002
- `backward-compatibility`：MEM-INC-014
- `baseline`：MEM-SOP-004
- `batch-alter-table`：MEM-INC-020
- `bigint`：MEM-INC-008
- `botocore`：MEM-INC-044
- `boundary`：MEM-INC-011
- `branch-audit`：MEM-INC-036
- `budget`：MEM-INC-007
- `bypass`：MEM-INC-011
- `callback`：MEM-INC-049
- `canonical`：MEM-INC-014
- `capability`：MEM-DEC-001
- `capability-wiring`：MEM-INC-027
- `check-constraint`：MEM-INC-003, MEM-INC-012, MEM-INC-013
- `check-lock`：MEM-SOP-002, MEM-SOP-003
- `chunked-read`：MEM-INC-010
- `ci`：MEM-INC-005, MEM-INC-025, MEM-INC-034, MEM-SOP-004
- `ci-environment`：MEM-INC-030
- `ci-gate`：MEM-INC-016
- `ci-only-failure`：MEM-INC-042
- `claim-boundary`：MEM-REQ-001
- `column-name`：MEM-INC-002
- `composite-fk`：MEM-INC-026
- `container_restart`：MEM-OPS-002
- `contract`：MEM-INC-006, MEM-INC-008
- `contract-drift`：MEM-INC-033, MEM-INC-039
- `contract-first`：MEM-INC-016
- `contract-strategy`：MEM-SOP-003
- `contracts`：MEM-INC-035
- `cors`：MEM-INC-043
- `count-shape`：MEM-CHG-004
- `csp`：MEM-INC-043
- `data-fabrication`：MEM-INC-010
- `data-fix`：MEM-CHG-001
- `datetime`：MEM-INC-021, MEM-INC-041
- `db-constraint`：MEM-INC-006
- `dead-code`：MEM-INC-006, MEM-INC-027
- `decimal`：MEM-INC-021
- `dependency-injection`：MEM-INC-042
- `dependency-lock`：MEM-INC-025
- `deployment`：MEM-INC-043
- `deserialization`：MEM-INC-014
- `dialect`：MEM-INC-013
- `dispatch`：MEM-INC-003
- `dns`：MEM-INC-043
- `domain-boundary`：MEM-INC-040
- `domain-invariant`：MEM-INC-022
- `down-revision`：MEM-INC-018
- `dpo`：MEM-DEC-002
- `drill`：MEM-INC-002, MEM-OPS-001
- `e2e`：MEM-INC-005, MEM-INC-039
- `e2e-test`：MEM-INC-029
- `edge-agent`：MEM-INC-031
- `enum`：MEM-DEC-001, MEM-INC-012
- `env-state`：MEM-CHG-002
- `env-var`：MEM-INC-043
- `environment-isolation`：MEM-INC-044
- `episode-readiness`：MEM-INC-051
- `error-handling`：MEM-INC-048
- `export`：MEM-CHG-002, MEM-INC-040
- `failure-closure`：MEM-INC-048
- `fake-drift`：MEM-INC-031
- `false-failure`：MEM-INC-034
- `false-negative`：MEM-INC-042, MEM-INC-043
- `false-positive`：MEM-SOP-004
- `feature-naming`：MEM-CHG-002
- `filterwarnings`：MEM-INC-019
- `fixture`：MEM-INC-004, MEM-SOP-001
- `flaky`：MEM-INC-005, MEM-INC-009
- `flush-ordering`：MEM-INC-026
- `foreign-key`：MEM-INC-026
- `format`：MEM-DEC-001
- `formatting`：MEM-INC-034
- `frame-boundary`：MEM-INC-046
- `frame-level`：MEM-REQ-001
- `frontend`：MEM-INC-046
- `frontend-parser`：MEM-INC-039
- `gate`：MEM-SOP-001
- `git`：MEM-INC-036
- `golden`：MEM-INC-005
- `golden-path`：MEM-INC-004, MEM-SOP-001
- `greenlet`：MEM-INC-025
- `guard-triggers`：MEM-INC-020
- `hash-checking`：MEM-INC-025
- `hdf5`：MEM-INC-004, MEM-INC-010, MEM-SOP-001
- `healthcheck`：MEM-INC-045
- `http-header-case`：MEM-INC-029
- `huggingface`：MEM-INC-051
- `idempotency`：MEM-INC-023, MEM-INC-027, MEM-INC-047, MEM-INC-049
- `if-match`：MEM-INC-031
- `integration-test`：MEM-INC-033
- `integrity-error`：MEM-INC-001
- `invariant`：MEM-OPS-001
- `json`：MEM-INC-008
- `json-label`：MEM-DEC-002
- `json-schema`：MEM-INC-014
- `jsonb`：MEM-INC-021
- `jsonl`：MEM-CHG-004
- `launchd`：MEM-INC-043, MEM-INC-045
- `lazy-import`：MEM-INC-030
- `le-robot`：MEM-INC-051
- `least-privilege`：MEM-INC-028
- `lerobot`：MEM-CHG-002, MEM-CHG-003, MEM-CHG-004, MEM-REQ-001
- `level`：MEM-DEC-001
- `limit`：MEM-INC-007
- `lineage`：MEM-INC-006, MEM-INC-007, MEM-INC-050
- `local-dev-exception`：MEM-INC-028
- `local-green-vs-ci-green`：MEM-INC-030
- `local-service`：MEM-INC-045
- `log-length`：MEM-INC-048
- `magic-number`：MEM-INC-005
- `maintenance`：MEM-OPS-002
- `make-check`：MEM-INC-044
- `mcap`：MEM-INC-004
- `memory-nebula`：MEM-INC-045
- `merge-conflict`：MEM-INC-015, MEM-INC-018
- `metadata-contract`：MEM-INC-051
- `metadata-only`：MEM-REQ-001
- `migration`：MEM-CHG-001, MEM-INC-003, MEM-INC-012, MEM-INC-013
- `migration-chain`：MEM-INC-018
- `migration-number`：MEM-SOP-002, MEM-SOP-003
- `minimal-deps`：MEM-INC-030
- `minio`：MEM-INC-009, MEM-OPS-001
- `model-naming`：MEM-INC-019
- `modelops`：MEM-INC-049
- `multiple-heads`：MEM-INC-018
- `multiview`：MEM-INC-046, MEM-INC-051
- `n-plus-1`：MEM-INC-024
- `naive-datetime`：MEM-INC-022, MEM-INC-029
- `namespace-collision`：MEM-INC-032
- `nanosecond`：MEM-INC-008
- `nested-columns`：MEM-CHG-003
- `nosemgrep`：MEM-SOP-004
- `object-storage`：MEM-INC-042
- `off-by-n`：MEM-INC-010
- `openapi`：MEM-INC-015, MEM-INC-017, MEM-INC-035
- `optimistic-lock`：MEM-INC-011, MEM-INC-031
- `outbound`：MEM-INC-028
- `outbox`：MEM-CHG-001, MEM-INC-001, MEM-INC-003, MEM-INC-027, MEM-INC-049, MEM-OPS-002
- `output-ref`：MEM-INC-050
- `overlap`：MEM-INC-046
- `pagination`：MEM-INC-007
- `pairwise`：MEM-DEC-002
- `parallel`：MEM-INC-009, MEM-SOP-002, MEM-SOP-003
- `parallel-pr`：MEM-INC-015, MEM-INC-018
- `parity`：MEM-INC-016
- `parquet`：MEM-CHG-003, MEM-INC-004
- `partitioning`：MEM-OPS-002
- `pending`：MEM-CHG-001
- `performance-regression`：MEM-INC-024
- `pg_stat`：MEM-OPS-002
- `pip-compile`：MEM-INC-025
- `pipeline`：MEM-INC-011
- `platform-marker`：MEM-INC-025
- `position-bias`：MEM-DEC-002
- `postgres`：MEM-INC-003, MEM-INC-009, MEM-INC-012, MEM-INC-013, MEM-OPS-001, MEM-OPS-002
- `precision`：MEM-INC-008, MEM-INC-021
- `preference`：MEM-DEC-002
- `preflight`：MEM-INC-034
- `presigned-url`：MEM-INC-031
- `processing-pipeline`：MEM-INC-033, MEM-INC-047, MEM-INC-048, MEM-INC-050
- `processing-run`：MEM-INC-011, MEM-INC-012
- `projection`：MEM-INC-006, MEM-INC-007
- `pytest`：MEM-INC-019, MEM-INC-032, MEM-INC-044
- `python312`：MEM-INC-044
- `query-count`：MEM-INC-024
- `raw-assets`：MEM-INC-051
- `raw_asset`：MEM-INC-001
- `readiness`：MEM-OPS-002
- `rebase`：MEM-INC-035
- `recorded`：MEM-CHG-001
- `recursion`：MEM-INC-007
- `redocly`：MEM-INC-017
- `ref-resolution`：MEM-INC-017
- `repository-boundary`：MEM-INC-022
- `resource-preallocation`：MEM-INC-015, MEM-SOP-002, MEM-SOP-003
- `restore`：MEM-OPS-001
- `retention`：MEM-OPS-002
- `retry`：MEM-INC-001, MEM-INC-047
- `rpo`：MEM-INC-002, MEM-OPS-001
- `rto`：MEM-OPS-001
- `ruff`：MEM-INC-034
- `sample`：MEM-INC-004, MEM-SOP-001
- `sast`：MEM-SOP-004
- `savepoint`：MEM-INC-001
- `sawarning`：MEM-INC-019
- `sbom`：MEM-INC-025
- `schema`：MEM-DEC-002, MEM-INC-013
- `schema-evolution`：MEM-INC-014
- `scripts-tests`：MEM-INC-030, MEM-INC-032
- `seed-data`：MEM-INC-029
- `semgrep`：MEM-SOP-004
- `serialization`：MEM-INC-014, MEM-INC-021
- `service-id`：MEM-INC-045
- `session`：MEM-INC-006
- `sha256`：MEM-INC-004, MEM-SOP-001
- `shape`：MEM-INC-010
- `silent-failure`：MEM-INC-002, MEM-INC-040, MEM-INC-043
- `silent-loss`：MEM-INC-035
- `silent-skip`：MEM-INC-033
- `silent-zero`：MEM-INC-041
- `single-point`：MEM-INC-015
- `slice`：MEM-INC-010
- `sop`：MEM-SOP-001, MEM-SOP-002, MEM-SOP-003
- `spool`：MEM-OPS-001
- `sql`：MEM-INC-002
- `sql-injection`：MEM-SOP-004
- `sql-window`：MEM-INC-041
- `sqlalchemy`：MEM-INC-013, MEM-INC-019, MEM-INC-026, MEM-INC-037
- `sqlalchemy-events`：MEM-INC-024
- `sqlite`：MEM-INC-013, MEM-INC-018, MEM-INC-020, MEM-INC-022, MEM-INC-029, MEM-INC-041, MEM-INC-044
- `ssrf`：MEM-INC-028, MEM-SOP-004
- `stage`：MEM-INC-012
- `stats`：MEM-CHG-004
- `status`：MEM-INC-003, MEM-REQ-001
- `stream-extraction`：MEM-INC-012
- `strict-mode`：MEM-INC-016
- `subagent`：MEM-SOP-003
- `swagger-lint`：MEM-INC-017
- `sync`：MEM-INC-045
- `synthetic`：MEM-INC-004
- `sys-modules`：MEM-INC-032
- `table_growth`：MEM-OPS-002
- `test-contention`：MEM-INC-009
- `test-seeding`：MEM-INC-026
- `testing`：MEM-INC-042
- `threshold`：MEM-OPS-002
- `time-sensitive`：MEM-INC-009
- `timeline`：MEM-INC-046
- `timestamp`：MEM-INC-008
- `timestamp-normalize`：MEM-INC-033
- `timezone`：MEM-INC-022, MEM-INC-041
- `training-gate`：MEM-CHG-002, MEM-CHG-003, MEM-CHG-004
- `training-ready`：MEM-REQ-001
- `transaction`：MEM-INC-049
- `trigger-rename`：MEM-INC-020
- `type-coercion`：MEM-INC-021
- `type-mismatch`：MEM-INC-040
- `unique-constraint`：MEM-INC-023, MEM-INC-047
- `unique-index`：MEM-INC-001
- `unmerged-asset`：MEM-INC-036
- `url-guard`：MEM-INC-028
- `uuid`：MEM-INC-040
- `v1.1`：MEM-INC-014
- `v21`：MEM-CHG-002
- `verification`：MEM-INC-036
- `version-bump`：MEM-INC-015, MEM-INC-035, MEM-SOP-002
- `version-conflict`：MEM-INC-011, MEM-INC-031
- `video-chain`：MEM-INC-033
- `video-decode`：MEM-INC-047, MEM-INC-050
- `video-frames`：MEM-INC-047, MEM-INC-050
- `video-range`：MEM-INC-051
- `warning`：MEM-INC-044
- `webhook`：MEM-INC-023, MEM-INC-027, MEM-INC-029
- `worker`：MEM-INC-001, MEM-INC-048
- `worktree`：MEM-INC-009, MEM-SOP-002
- `worktree-cleanup`：MEM-INC-036
- `write-amplification`：MEM-INC-023
- `yaml`：MEM-INC-017
- `事务`：MEM-INC-038
- `刷新令牌`：MEM-INC-038
- `安全`：MEM-INC-038
- `认证`：MEM-INC-038
- `迁移测试`：MEM-INC-037
