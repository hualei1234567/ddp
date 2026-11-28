### MEM-INC-035 | 并行 PR 的契约版本号在变基时被主线覆盖——必须变基后在最新 main 上重新提升

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-11-29`
- **适用范围**：项目 `DDP` | 环节 `契约版本管理` | 批次/资产 `packages/contracts/openapi.yaml` | 密级 `INTERNAL`
- **核心结论**：两个并行 PR 各自把 `openapi.yaml` 的 `version` 从同一基线 bump 出去（如 A→1.41.0、B→1.42.0），先合并的那个进入 main；后一个执行 `git rebase origin/main` 时，其补丁的「前像」已不匹配（补丁记录的是 `1.40.0 → 1.42.0`，而现在文件里是 `1.41.0`），**版本 bump 会静默丢失**，文件回落到主线版本。若不做检查就推送，等于两个 PR 共用一个版本号，破坏契约版本的可追溯性。
- **关键依据与细节**：
  - 实测（2026-11-29，PR #184）：`openapi.yaml` 由 1.40.0 → 1.42.0；#181 先合入把 main 推到 1.41.0；#184 `git rebase origin/main` 成功后，`grep '^  version'` 显示 **1.41.0**，bump 丢失。
  - 处置：变基后**重新** `sed -i '' 's/^  version: 1.41.0$/  version: 1.42.0/'`，再跑 parity 与测试，单独提交一个 `chore(contracts): 变基后重新提升契约版本`（让意图显式留痕）。
  - 注意 `openapi.yaml` 里 version 出现两处（info.version 与 servers 附近），`sed` 用行首锚定一次替换全部匹配。
  - 同类问题见 [[MEM-INC-015-contract-version-parallel-bump-conflict]]（该卡讲的是**冲突**；本卡讲的是**静默丢失**——更隐蔽，因为 git 不报错）。
  - 开放枚举新增值的兼容性判定另见 [[ddp-open-enum-compat-check]]。
- **影响与后续动作**：
  - 变基任何含契约版本 bump 的分支后，**必须** `grep -n '^  version' packages/contracts/openapi.yaml` 复核，不能假定补丁已生效。
  - 提交前跑 `backend/.venv/bin/python scripts/check_contract_parity.py --strict`，它不会拦版本号丢失，只能靠人工/grep 复核。

#### 工程扩展字段

- **check_ref**：`packages/contracts/openapi.yaml`（`info.version` 与第二处 version 声明）
- **recurrence**：`2`
- **tags**：contracts,version-bump,rebase,silent-loss,openapi
