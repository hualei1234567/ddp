### MEM-INC-036 | 遗留 worktree 里的资产「看起来已合并」——必须 diff 分支而不是靠文件名推断

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-11-29`
- **适用范围**：项目 `DDP` | 环节 `分支收尾 / 遗留清理` | 批次/资产 `feat/v61-loop`、`backend/tests/api/test_modelops_feedback_loop_e2e.py` | 密级 `INTERNAL`
- **核心结论**：收尾遗留 worktree 时，我见到 main 里已有 `scripts/e2e/v61_training_closed_loop.py`，就判定 `feat/v61-loop` 分支的成果已合并并准备删除。实际上该分支还有一个 **200 行的 `backend/tests/api/test_modelops_feedback_loop_e2e.py`**（Badcase→DataRequest→link-retest→close 的 API 层闭环 E2E）和一个证据 README，**从未进入 main**。同名/近名产物存在于 main ≠ 该分支的所有改动都已合并。
- **关键依据与细节**：
  - 实测（2026-11-29）：`git log --oneline origin/main..feat/v61-loop` 有 1 条提交；
    `git diff origin/main...feat/v61-loop --stat` 显示 276 行新增（测试 200 + 证据 76）；
    `ls backend/tests/api/test_modelops_feedback_loop_e2e.py` 在 main 上**不存在**。
  - 正确判定三步（都必须做）：
    1. `git log --oneline origin/main..<branch>` 看是否还有提交；
    2. `git diff origin/main...<branch> --stat` 看**具体文件**，不是只看有无提交；
    3. 对每个文件在主干上 `git cat-file -e origin/main:<path>` 确认存在性。
  - 反例（对照）：`feat/v61-adr` 的 ADR 与 #179 合并后的文件 `diff` 完全一致 → 可安全删；
    `feat/v61-gatebvideo` 的脚本是 main 上同名文件的**旧版**（824 行差异）→ 可安全丢弃。
    这两种「看起来像遗漏」其实都不是，只有逐文件核对才分得清。
  - 修补路径：在最新 main 上变基 → 本地跑该测试（1 passed）→ 开 PR（#187）而不是直接改主干。
- **影响与后续动作**：
  - 任何「清理 worktree/分支」的操作，之前必须逐文件 `git diff` + 主干存在性校验，禁止凭文件名或主观印象判定"已合并"。
  - 删分支属于不可逆操作，判定不清时**保留分支**是零成本选择。
  - 相关：[[MEM-INC-027-unwired-capability]]（同样是"看起来有"与"实际生效"的差距）。

#### 工程扩展字段

- **check_ref**：`backend/tests/api/test_modelops_feedback_loop_e2e.py`（该文件现由 PR #187 补入主干）
- **recurrence**：`1`
- **tags**：git,worktree-cleanup,branch-audit,unmerged-asset,verification
