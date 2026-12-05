# 服务端帧权威校验本地验证报告（2026-12-05）

## 1. 范围与版本

- 验证角色：verifier 独立验证（团队共享任务 task-3）。
- 工作区分支：`fix/annotation-sample-set-pagination`；验证对象为工作区未提交改动（帧血缘/服务端帧权威校验实现 + 契约 + 前端工作台），未覆盖、未暂存、未提交。
- 验证窗口：2026-12-05 18:40–19:25（Asia/Shanghai）。
- 前置条件：task-1（Ruff E501 修复与 #38 帧血缘收尾，含格式化收尾 8 文件）与 task-2（契约与前端测试修复）均已 completed 后执行。
- **声明：本地代码级验证，不含部署运行态/staging/硬件，对应旧板任务 #39「验证帧闭环与回滚」的本地可执行部分。**
- 约束：仅执行测试/检查命令与撰写本记录；不修改业务代码；不执行 alembic 写真实库操作；不提交 git。

## 2. 验证命令与真实结果

### 2.1 后端全量测试

```bash
cd backend && .venv/bin/python -m pytest -q tests -o addopts=''
```

结果：**PASS**，退出码 `0`。真实摘要行：

```text
4503 passed, 93 skipped in 1165.70s (0:19:25)
```

0 failed、0 error。4596 项收集（4503 passed + 93 skipped）。

### 2.2 后端 lint 与格式

```bash
cd backend && .venv/bin/ruff check app tests migrations
cd backend && .venv/bin/ruff format --check app tests migrations
```

结果：两项均 **PASS**，退出码 `0`。

- `ruff check`：`All checks passed!`（0 error；task-1 已修复 `tests/api/test_cors.py:91` E501）
- `ruff format --check`：`1326 files already formatted`（task-1 格式化收尾后全绿）

### 2.3 迁移往返（0095 upgrade/downgrade/upgrade）

以既有测试结果为准，未对真实库执行 downgrade：

```bash
cd backend && .venv/bin/python -m pytest -q tests/migrations/test_annotation_frame_span_migration.py -o addopts=''
```

结果：**PASS**，退出码 `0`，`1 passed in 1.25s`。

- 测试 `test_frame_span_migration_upgrade_downgrade_and_guard` 在 pytest `tmp_path` sqlite 临时库上执行 `upgrade 0094 → upgrade 0095 → downgrade 0094 → upgrade 0095`，断言 `annotation_records.frame_span` 列的存在/缺失往返一致；与真实数据库完全隔离。
- 0095 downgrade 含数据保全护栏（`frame_span` 有数据则拒绝回滚），护栏逻辑由该测试覆盖。

### 2.4 完整门禁（迁移契约检查含在内）

```bash
cd /Users/hualei/vscodeworkspace/ddp && make check
```

结果：**PASS**，退出码 `0`，10/10 步全部通过，无失败项；全程约 24 分钟（18:40–19:24）。各步真实摘要：

| 步骤 | 内容 | 真实结果 |
|---|---|---|
| [1/10] | 后端 ruff check + format | `All checks passed!` + `1326 files already formatted` |
| [2/10] | 后端 pytest + 覆盖率门槛 | 进度至 `[100%]` 无失败标记；`TOTAL 119492 9512 92%`（门槛 85%），步骤退出码 0 |
| [3/10] | 前端 typecheck / ESLint / vitest | `Test Files 180 passed \| 4 skipped (184)`；`Tests 1367 passed \| 19 skipped (1386)` |
| [4/10] | 前端构建 | `✓ built in 2.44s`（仅既有 chunk >500kB 非阻断警告） |
| [5/10] | Secret 扫描 | 通过（无输出即通过） |
| [6/10] | Agent Bash 守卫测试 | `249 passed in 7.88s` |
| [7/10] | outbox 事件归类自检 | 通过（契约一致性前置输出无错误） |
| [8/10] | 契约一致性（`--strict`，基线外差异红灯） | `契约一致性检查通过：无新增差异（基线内已接受 83 项）` |
| [9/10] | Canonical JSON Schema 一致 | `Canonical JSON Schema 已同步（6 个文件）` |
| [10/10] | 记忆库校验与星云同步 | `记忆库校验通过：64 张卡片（ACTIVE 64）`，`记忆星云同步完成` |

说明：第 2 步 coverage 模式下 pytest 最终总结行未打印至合并日志（进度点 `[100%]` 无 `F`/`E` 标记、`coverage report --fail-under=85` 通过、步骤退出码 0 可证该步全绿）；独立全量摘要行以 §2.1 为准。

### 2.5 前端构建

```bash
cd apps/web && npm run build
```

结果：**PASS**，退出码 `0`。

```text
dist/static/index-C-uAab3X.js   2,372.45 kB │ gzip: 733.62 kB
✓ built in 2.64s
```

既有非阻断警告：主 chunk 超过 Vite 500kB 提示阈值（与上一轮验收记录一致，未伪报为失败）。

## 3. 验证对象状态矩阵

| 验证对象 | 状态 | 证据 |
|---|---|---|
| 后端全量回归（含帧血缘 span 校验、提交 API、解码阶段、迁移往返） | **PASS** | `4503 passed, 93 skipped`，exit 0 |
| 后端 lint（E501 等）与格式门禁 | **PASS** | ruff check 0 error；format --check 全绿，exit 0 |
| 迁移 0095 upgrade/downgrade/upgrade 往返 | **PASS** | 临时 sqlite 库测试 `1 passed`，exit 0；未触碰真实库 |
| 迁移契约检查（契约 parity --strict） | **PASS** | make check 第 8 步：无新增差异（基线内 83 项） |
| 前端 typecheck / lint / 单元测试 | **PASS** | make check 第 3 步：1367 passed \| 19 skipped |
| 前端生产构建 | **PASS** | exit 0（chunk 体积警告非阻断） |
| Secret 扫描 / Agent 守卫 / outbox / Canonical Schema / 记忆库 | **PASS** | make check 第 5–10 步全过，exit 0 |
| 部署运行态 / staging / 真实硬件 | **NOT RUN** | 超出本地可执行范围，见 §4 |

## 4. NOT RUN 清单与原因（旧板任务 #39 外部项）

以下项不在本次本地验证范围内，保持 NOT RUN，原因均为需外部条件：

1. **部署运行态验证**（staging/生产 API、隧道、媒体公网入口）：需部署环境与授权会话，本地代码级验证不替代。
2. **staging 迁移演练**（真实库 alembic upgrade/downgrade 演练）：不写真实/生产数据库；0095 downgrade 数据保全护栏已由临时库测试覆盖（§2.3）。
3. **真实硬件/设备链路**：无设备与 SDK 授权。

## 5. 结论

**本地可执行验证项全部 PASS（5/5 命令类验证 + make check 10/10 步）。** 服务端帧权威校验改动（帧血缘领域函数、提交校验链、migration 0095、端口/DI、契约、前端工作台）在本工作区未提交状态下通过了全部本地门禁。

- 旧板任务 #39「验证帧闭环与回滚」：共享任务板查询 `team_task_get("39")` 返回 not found（旧板与本会话共享板为两个命名空间，板上仅 task-1~task-4）。按约定旧板 #39 的落盘闭环由 lead 收尾执行；本报告即其本地可执行部分的真实证据。
- 遗留非阻断项：前端主 bundle >500kB 警告（既有，性能治理跟踪）；记忆库 7 张卡片复发 >1 提示（make check 第 10 步建议项）。
