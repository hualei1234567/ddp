# DDP-V71-AUDIT-QA：测试体系、CI 与真实链路证据审计

## 1. 范围、版本与结论

- Task ID：`DDP-V71-AUDIT-QA`。
- 审计时间：2026-12-24；当前分支：`fix/annotation-sample-set-pagination`；HEAD：`9f61cf5`。
- V7.1 口径：以本机蓝图包 `/Users/hualei/Downloads/DDP_V7.1_收官建设蓝图包_FINAL/16_V7.1最终验收清单.md:3-77` 为准，覆盖 A–I 九类验收维度。
- 审计范围：`Makefile`、`scripts/check*`、`.github/workflows`、`backend/tests`、`apps/web` 测试、`services` 测试、`docs/testing/evidence` 与路线/验收报告。
- 非目标：未修改业务代码、测试、配置、契约、迁移；未部署、未迁移、未删除数据、未写生产数据。
- 总结结论：**测试资产较完整，软件代码门禁有局部闭环；V7.1 真实业务、部署、恢复、硬件和训练消费证据仍不完整，当前不允许进入下一阶段发布门禁。**

当前工作区不是干净发布基线：`git status --short` 显示未跟踪 `.codex/`、`.planning/`、`.vscode/`、`backend/.coverage`。这直接阻断 V7.1 A-1「工作区无未解释改动」。

## 2. 本轮只读命令与真实结果

### 2.1 本轮执行并通过

| 命令 | 真实结果 |
|---|---|
| `bash -n scripts/check.sh` | PASS，退出码 0 |
| `bash -n scripts/check_sast.sh` | PASS，退出码 0 |
| `python3 scripts/check_secrets.py` | PASS，`Secret 扫描通过` |
| `backend/.venv/bin/python scripts/check_outbox_events.py` | PASS；扫描 275 类事件，7 个投递类均有消费者、测试和文档 |
| `backend/.venv/bin/python scripts/check_contract_parity.py --strict` | PASS，退出码 0；但输出 14 个实现超前路由，新增 5 个实现错误码，契约侧列出 9 个生效契约超前项；通过原因是 parity baseline 接受差异 |
| `backend/.venv/bin/python scripts/export_canonical_schemas.py --check` | PASS，6 个 Schema 同步 |
| `backend/.venv/bin/python scripts/check_memory.py` | PASS；64 张 ACTIVE 卡片，7 张复发次数大于 1 的提示 |
| `backend/.venv/bin/python scripts/check_adapter_capability.py` | PASS；7 个格式档案、2 个内置 Adapter evidence 存在 |
| `cd backend && .venv/bin/alembic heads` | PASS；单一 `0095 (head)` |
| `backend/.venv/bin/python -m pytest --collect-only -q -p no:cacheprovider` | PASS，完成收集；未执行测试体，不等同测试通过 |

### 2.2 本轮明确 NOT RUN / BLOCKED

| 命令/范围 | 状态与原因 |
|---|---|
| `make check` | **NOT RUN**。该入口会执行 coverage/pytest、前端构建，并调用记忆星云同步；本任务限定只读审计，未启动这些有本地产物或外部副作用的步骤 |
| 全量后端 pytest | **NOT RUN**；本轮仅收集测试，不以收集结果冒充运行结果 |
| `apps/web` Vitest/typecheck/lint/build | **NOT RUN**；历史报告结果不代表当前 HEAD |
| Playwright E2E | **NOT RUN**；需要本地栈/MinIO/临时数据库并会写运行产物 |
| `services/*/tests` | **NOT RUN**；当前 Make/CI 未纳入这些测试，未擅自补跑独立服务环境 |
| `scripts/check_cloud_storage.py` | **BLOCKED/NOT RUN**；该脚本会对外部 PostgreSQL/R2 做写入后删除探针，不符合本轮只读范围 |
| SAST 实际扫描 | **NOT RUN**；仅做了 `bash -n`，未运行 Semgrep 引擎 |

历史结果仅作证据索引，不作当前 HEAD 的运行证明：`docs/testing/evidence/2026-12-05-frame-authority-local-verification.md:53-72` 记录过 10/10 `make check` 通过；`docs/testing/evidence/2026-12-05-close-loop-independent-acceptance.md:56-72` 记录过同入口首个失败为 `backend/tests/api/test_cors.py:91` 的 Ruff E501。两者均需在当前可冻结提交上重新执行才能形成当前门禁结论。

## 3. V7.1 A–I 维度覆盖矩阵

状态含义：`VERIFIED` 仅表示当前代码/静态检查或有效历史证据支持的局部结论；`PARTIAL` 表示存在实现和测试但链路或证据不完整；`BLOCKED` 表示外部条件缺失；`NOT RUN` 表示本轮没有执行。

| V7.1 维度 | 当前状态 | 已有证据 | 未闭环、假绿风险与优先补验收 |
|---|---|---|---|
| A 基线与工程 | **PARTIAL** | Alembic 单 head；secret/outbox/Canonical/memory/adapter 静态门禁通过；`Makefile:49-50` 有 `make check` 入口；`scripts/check.sh:18-68` 有 10 步本地门禁 | 工作区有未跟踪改动；本轮 `make check` NOT RUN；CI 没有直接执行 `make check`，而是拆成多个 job，且后端 CI 没有 coverage 门槛（`.github/workflows/ci.yml:15-66`）。优先：在冻结提交执行并归档完整门禁；将服务测试、coverage 结果与 E2E artifact 纳入统一必过门禁 |
| B 数据接入与 Pipeline | **PARTIAL** | 后端 API/application/infrastructure/worker 测试数量较多；`scripts/e2e/README.md:6-21` 明确本地栈和真实栈边界；V5.1 真实样本 + PG + MinIO 证据在 `docs/testing/evidence/2026-11-25-v51-full-chain/README.md:1-101` | `backend/tests/e2e/test_main_chain_e2e.py:1-15` 明确使用内存存储替身，不能证明真实对象存储；历史 Human-1M 链路只到导入/媒体资产/质量/人工审核，不进入 Episode/标注/Dataset/训练（`docs/testing/主链端到端与可追溯性验收-2026-11-17.md:21-29`）。优先：固定 Golden Sample，真实 PG+MinIO 从登记→上传→Worker→Artifact→Episode→质量→Dataset 重复执行，并核对幂等/重试/中断恢复 |
| C 多模态 | **PARTIAL** | `docs/testing/evidence/2026-12-04-lerobot-v3-real-read/README.md:30-57` 有固定 HF revision、官方 LeRobot 0.4.0、3 路视频、Episode 0 逐帧读取、ffprobe 对账证据；当前视频 Worker 测试断言 `frame_object_ref` 与 `frame_hash`（`backend/tests/workers/test_processing_worker_video.py:200-218`） | 该证据是历史隔离环境实跑，未证明当前 HEAD 的部署链路；真实硬件仍缺失。默认公网数据测试需显式环境变量（`backend/tests/e2e/test_public_droid_time_manifest.py:44-47`），真实 HDF5 也需本地路径。优先：在当前冻结提交复跑 G0–G5，归档媒体对象 hash、PTS、帧索引、Observation/Action 对齐、Dataset 引用与官方 Loader 输出 |
| D 标注与质量 | **PARTIAL** | 前端有大量组件/服务状态测试；真实栈标注 E2E 的入口和步骤定义在 `scripts/e2e/README.md:52-93`；后端定向 29 passed 的历史证据见 `docs/testing/evidence/2026-12-05-close-loop-independent-acceptance.md:17-36` | 本地栈 E2E 对标注控制台按设计 skipped（`scripts/e2e/README.md:13-21`）；组件/解析测试不能证明真实 API、媒体、任务分配、复核、仲裁和落库共同成立。优先：真实 PG+MinIO 运行标注控制台→提交→复核→仲裁，并查询 submission/record/audit 落库；补 Episode 版本漂移负向用例 |
| E Dataset 与训练 | **PARTIAL** | Dataset/Manifest/Lineage/TrainingRun 有 API、领域、迁移和 worker 测试；历史 Loader/训练 Smoke 证据分别在 `docs/testing/evidence/2026-11-28-gate-a-video-loader/README.md:1-47` 与 `docs/testing/evidence/2026-11-28-gate-b-training/README.md:1-60` | V7.1 要求目标训练脚本真实 Batch、forward、Loss、optimizer step、Checkpoint reload；历史 GATE-B 仅 2 steps，且报告明确不声称收敛/GPU/策略可用。当前没有本轮训练消费复跑。优先：登记目标训练脚本、commit、依赖/镜像、Manifest hash，执行当前 Dataset 的真实 smoke 并回读 checkpoint |
| F ModelOps 与 Badcase | **PARTIAL** | `backend/tests/api/test_modelops_feedback_loop_e2e.py:34-172` 覆盖 Badcase→DataRequest 的 HTTP 闭环；`docs/testing/evidence/2026-11-28-v61-training-closed-loop/README.md:18-31` 记录训练证据→评测→Badcase→需求→复测→关闭的进程内闭环 | 现有证据明确使用内存 SQLite、显式替身（`docs/testing/evidence/2026-11-28-v61-training-closed-loop/README.md:9-14`），不能证明真实训练结果、真实评测服务、真实新 Dataset 对比。优先：用真实/已批准训练证据驱动一条 Badcase，完成根因分类、DataRequest、补标/检索/补采、新 Dataset、再评测，并保存前后指标与回归结论 |
| G UI/UX | **PARTIAL** | 前端 `184` 个测试文件；`apps/web/vite.config.ts:28-49` 说明 node/jsdom 分层；组件测试覆盖 Loading/Forbidden/Error/Partial/Stale 等多个状态，例如 `apps/web/src/pages/analytics/UsageQuotaTable.test.tsx:223-282`；Playwright 配置有 JSON/HTML/trace（`apps/web/playwright.config.ts:67-89`） | Vitest/组件测试不是六类工作台真实 API 可用性验收；CI E2E 固定 `11 passed/2 skipped`（`.github/workflows/ci.yml:142-190`），当前有 13 个 E2E 声明，属于硬编码易漂移门禁，历史事故也已记录在记忆卡。优先：真实栈跑六类工作台关键用户旅程，校验真实 API、无假数据、无效按钮、源记录下钻；将 E2E 断言改为按用例清单/标签校验而非固定总数 |
| H 安全与运维 | **PARTIAL/BLOCKED** | secret/outbox 静态检查通过；CI 有 Semgrep、secret、依赖审计步骤（`.github/workflows/ci.yml:288-325`）；备份恢复脚本守卫测试在 `scripts/tests/test_backup_restore_drill.py:30-145`；观测演练守卫在 `scripts/tests/test_observability_drills.py:32-173` | CI 的 `pip-audit` 设置为 `continue-on-error: true`（`.github/workflows/ci.yml:319-325`），不是真正阻断；服务测试未纳入；真实备份恢复、RPO/RTO、部署回滚和稳定公网入口没有当前证据。优先：隔离环境执行 PG/对象存储/配置/审计日志恢复演练，核对引用、Manifest hash、对象可读性并测量 RPO/RTO |
| I 发布判定 | **BLOCKED** | 历史报告均保留真实边界；最新独立验收报告结论为 PARTIAL，不允许 staging/生产（`docs/testing/独立验收闭环报告-2026-12-05.md:1-7`） | 当前无工作区冻结、无当前完整门禁、无稳定 staging/API、无用户发布批准；V7.1 清单要求所有 P0 关闭、P1 关闭或经用户批准延期、E0–E3 明确（蓝图 `16...md:68-77`）。结论：不允许进入下一阶段发布/部署；只允许继续测试补验收 |

## 4. CI、Make 与测试体系审计

### 4.1 `make check` 不是当前 CI 的同一门禁

- `Makefile:37-50` 的 `make test` 只运行后端 pytest 和前端 typecheck；`make check` 仅转调 `scripts/check.sh`。
- `scripts/check.sh:18-39` 执行后端 Ruff、带 85% coverage 的后端 pytest、前端 typecheck/lint/test/build；`scripts/check.sh:41-68` 再执行 secrets、scripts 守卫、outbox、契约 parity、Canonical 和 memory/nebula。
- `.coveragerc:3-12` 只统计 `backend/app`，不统计 `services`、`scripts`、前端或迁移；因此 85% 通过不能代表全仓覆盖。
- CI backend job 只运行 Ruff、Alembic upgrade/downgrade/upgrade 和普通 pytest（`.github/workflows/ci.yml:15-66`），未执行 `coverage --fail-under=85`。
- CI 前端 job 覆盖 typecheck、lint、Vitest、build（`.github/workflows/ci.yml:68-93`），E2E 独立 job 使用临时 SQLite、本地后端和 MinIO（`.github/workflows/ci.yml:95-205`），不是部署/真实栈验收。
- CI security job 的依赖漏洞扫描设置 `continue-on-error: true`，故依赖漏洞不会阻断 CI；Semgrep 本身是阻断的（`.github/workflows/ci.yml:304-325`）。
- `services/alert-receiver/tests`、`services/edge-agent/tests`、`services/local-adapter/tests` 共 13 个测试文件，当前 `Makefile`、`scripts/check.sh` 和 `.github/workflows/ci.yml` 均没有服务测试入口。该缺口属于 CI 覆盖缺陷，不是服务实现结论。

### 4.2 E2E 的可信度与假绿风险

- 正向设计是可信的：无 `DDP_E2E_BASE_URL` 时显式 skipped，而非 passed（`apps/web/e2e/support.ts:39-69`）；RBAC 用例还通过页面同源 request 直接断言 403/404，而不是只看按钮隐藏（`apps/web/e2e/support.ts:130-184`）。
- 但本地栈脚本使用临时 SQLite、临时 MinIO bucket 和本地 Header/JWT 身份（`apps/web/scripts/e2e/run-local-stack.sh:6-12`、`125-167`、`238-261`），只能证明受控软件集成，不等价于 staging/生产。
- CI 的 `passed/skipped/statuses.length` 是硬编码（`.github/workflows/ci.yml:172-190`）。当前 5 个 spec 共 13 个 `test()` 声明，暂时与 11 passed + 2 skipped 对齐；新增或拆分用例可能把门禁变成假红，也可能因白名单/统计逻辑漂移而错误放行，必须改成基于显式用例 ID/标签的结构化校验。

### 4.3 测试替身与真实证据分层

- 内存 SQLite/Fake storage/Fake gateway 的单测、API 集成测试能够证明状态机、错误码、权限逻辑和数据约束，但不能证明真实 PG/MinIO/外部模型/真实媒体字节。
- 真实 HF/LeRobot evidence 已有较强 E1 证据，但都必须与代码提交、依赖版本、Manifest hash 绑定；历史报告自己也明确“部署 API、staging、硬件”仍 BLOCKED/NOT RUN（`docs/testing/阶段7-HF-LeRobot最终验收报告-2026-12-04.md:113-120`、`133-168`）。
- 当前审计没有把任何 fixture、公开数据集、模拟训练、软件侧 Edge baseline 或浏览器页面 HTTP 200 升级为真实硬件 Pilot、生产训练或稳定部署通过。

## 5. 已闭环、未闭环与缺陷/风险

### 5.1 可认定为已闭环的局部能力

1. 当前静态工程门禁：脚本语法、secret、outbox 事件归类、Canonical schema、memory index、Adapter evidence、Alembic 单 head 均通过本轮只读检查。
2. 后端测试资产分层完整：API、application、domain、infrastructure、integration、migration、unit、worker、e2e 均有目录和测试文件；前端有服务/解析/组件/页面测试；Playwright 有显式 skip、JSON/HTML/trace 输出设计。
3. RBAC/跨项目负向 E2E 的测试设计可信度较高：既检查 UI，又直接请求服务端并禁止敏感内容泄漏。
4. 固定 HF revision 的真实 Parquet/视频/官方 Loader 证据存在；但它是历史证据，不能替代当前 HEAD 重跑。

### 5.2 未闭环或需要阻断的项

1. **P0：当前冻结基线缺失。** 工作区有未跟踪文件，本轮未执行完整 `make check`，不能给当前 HEAD 出“门禁通过”。
2. **P0：CI 覆盖面不一致。** `services/*/tests` 未进入 Make/CI；CI backend 也未执行本地 coverage 门槛；依赖审计仅告警。
3. **P0/P1：Golden Path 真实全链路未在当前提交闭环。** 真实导入证据与主链后续阶段之间存在历史报告已记录的边界；必须绑定当前 commit 再跑。
4. **P1：多模态 G0–G5 未形成当前提交的完整证据索引。** 真实 Loader 证据存在，但媒体部署访问、时间同步量化、Dataset 媒体引用和当前代码版本绑定仍需复验。
5. **P1：真实训练消费/Checkpoint reload 与真实模型环境未形成当前提交证据。** 既有 2-step Smoke 不能代表训练可用性。
6. **P1：Badcase 回流只有进程内/替身闭环证据。** 缺真实评测输出驱动的新 Dataset 对比和改善/回归证据。
7. **P1：备份恢复、RPO/RTO、部署回滚、稳定 DNS/TLS/Secrets 未验收。** 仅有守卫测试或历史说明不能代替演练。
8. **P2：E2E 计数硬编码。** 当前暂时对齐，但随用例变化易漂移；属于可复发假红/假绿风险。
9. **P2：契约 parity 通过依赖 baseline。** 本轮命令退出 0，但输出仍有 14 个实现超前路由、9 个生效契约超前项和字段差异；“无新增差异”不等于契约完全无漂移，需逐项收敛 baseline 与新增路由。

## 6. 优先补验收用例

按阻断优先级排序：

1. `QA-V71-A0`：在无未解释改动的冻结提交上运行完整 `make check`，保存每一步退出码、coverage、E2E JSON、契约 parity 和 artifact；同时独立运行 `services/*/tests`。
2. `QA-V71-B1`：真实 PG + MinIO Golden Path，从来源登记、固定 revision/SHA256、上传、重复提交、Worker、Artifact、Episode、质量、Dataset freeze 到 lineage 反查；重复执行并验证不重复产物。
3. `QA-V71-C1`：固定真实视频样本执行 G0–G5，核对 ffprobe、逐帧 PTS、frame hash/object ref、Observation/Action 对齐、Dataset 引用和官方 Loader 帧读取。
4. `QA-V71-D1`：真实栈标注任务分配→claim→提交→复核→仲裁，附 Episode 版本漂移、越权、审计记录和 DB 回读；补齐黄金题熔断/解除证据。
5. `QA-V71-E1/F1`：登记目标训练脚本及环境，执行真实 Batch/forward/Loss/optimizer step/Checkpoint reload；用真实 Evaluation 生成 Badcase，形成 DataRequest、新 Dataset 和前后对比评测。
6. `QA-V71-G1`：六类工作台真实 API 用户旅程，覆盖 Loading/Empty/Partial/Success/Failed/Retry/403/Stale/长任务，并用真实记录下钻；移除 E2E 固定总数断言。
7. `QA-V71-H1`：隔离环境备份恢复演练，覆盖 PG、对象存储、配置和审计日志，恢复后验证引用、Manifest hash、对象可读性并测量 RPO/RTO；再做部署健康检查、观察窗口和回滚演练。
8. `QA-V71-I1`：生成最终 E0–E3 证据索引、P0/P1 风险台账、部署/回滚说明和 Final Acceptance Report，取得用户批准后再决定发布范围。

## 7. 验收结论

- 范围与版本：已覆盖当前 HEAD `9f61cf5` 的测试入口/CI/证据静态核查，以及可复用的历史真实 evidence；未将历史报告当作当前运行结果。
- 测试命令与真实结果：本轮只读命令见第 2.1 节；`make check`、全量测试、前端运行、Playwright、服务测试、SAST 实扫均为 `NOT RUN` 或 `BLOCKED`，见第 2.2 节。
- 通过清单：静态脚本语法、secret、outbox、Canonical schema、memory、Adapter capability、Alembic 单 head、契约 parity（基线口径）通过。
- 失败/风险清单：当前工作区未冻结；CI 与 `make check` 不同口径；服务测试脱离门禁；E2E 计数硬编码；真实 Golden Path、恢复、训练/硬件、部署发布证据未在当前提交闭环。
- 未执行清单：全量 `make check`、运行态测试、服务测试、SAST 实扫、真实对象存储探针、部署/staging/生产/迁移/硬件/训练操作均未执行。
- 是否允许进入下一阶段：**不允许进入 staging/生产发布、部署、迁移或对外宣称 V7.1 收官通过。** 允许继续只读审计和经批准的补验收；真实硬件或目标训练环境缺失时，只能发布带 `BLOCKED` 的“软件收官候选”。

### 回滚说明

本次仅新增本报告文件，未改业务、测试、配置、契约、迁移或生产数据；如需撤销本次文档，删除该 `docs/testing/**` 文件即可，不影响运行系统。
