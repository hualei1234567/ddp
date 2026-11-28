### MEM-INC-034 | CI 的 `ruff` 步骤含 `ruff format --check`——本地只跑 `ruff check` 会让 PR 在 44 秒内直接红

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-11-29`
- **适用范围**：项目 `DDP` | 环节 `CI / 本地验证` | 批次/资产 `.github/workflows/ci.yml` 的「后端」job | 密级 `INTERNAL`
- **核心结论**：CI 后端 job 的第 6 步名为 `ruff`，实际同时执行 `ruff check` **与** `ruff format --check`。本地若只跑 `ruff check`（以及 `ruff format <指定文件>` 只覆盖部分文件），格式未对齐的文件不会被发现，PR 会在 **44 秒**内失败且后续 Alembic/pytest 全部 skipped——看起来像"环境问题"，实际是格式问题。
- **关键依据与细节**：
  - 实测（2026-11-29，PR #184）：本地 `ruff check .` = All checks passed，但 `ruff format --check .` 报 3 个文件待格式化；CI 的 ruff 步骤随即失败，Alembic/pytest 全为 skipped。
  - 正确本地预检（必须在 `backend/` 目录、覆盖全仓而非仅改动文件）：
    ```bash
    cd backend
    .venv/bin/python -m ruff check .
    .venv/bin/python -m ruff format --check .
    ```
  - 只对改动文件跑 `ruff format <file>` 是**不足够**的：编辑过程中可能引入其他文件的格式漂移，也可能是新文件从未格式化过。
  - 判断技巧：后端 job 在 1 分钟内失败、且第 7 步起全是 `skipped` → 几乎一定是第 6 步 ruff，不必去查测试。
- **影响与后续动作**：
  - 任何提交前，`ruff check .` 与 `ruff format --check .` **两条都要跑**，范围是 `backend/` 全仓。
  - `scripts/check.sh` 已包含这两步；本地用 `make check` 可覆盖，但耗时；快速预检至少跑这两条。

#### 工程扩展字段

- **check_ref**：`.github/workflows/ci.yml`（后端 job 的 `ruff` 步骤，含 `format --check`）
- **recurrence**：`1`
- **tags**：ci,ruff,formatting,false-failure,preflight
