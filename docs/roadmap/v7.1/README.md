# DDP V7.1 收官建设

本目录是 DDP V7.1 的仓库内执行基线。V7.1 蓝图原包位于本机：
`/Users/hualei/Downloads/DDP_V7.1_收官建设蓝图包_FINAL`。

## 当前入口

- [S0 当前基线与差距矩阵](./V71_S0_Current_Baseline_and_Gap_Matrix-2026-12-24.md)
- [S0 审计报告：测试体系与真实证据](../../testing/DDP-V71-AUDIT-QA-测试体系与真实证据审计-2026-12-24.md)
- [S0 审计报告：架构与工程治理](../../architecture/DDP-V71-AUDIT-ARCH-2026-12-24.md)

## 执行口径

1. 先核对当前代码、测试和运行结果，再引用历史 V6.1/V5.1 报告。
2. 复用已有 Domain、Application、Worker、Schema、UI 和测试；不建立平行引擎。
3. `packages/contracts/**`、`backend/migrations/**`、权限矩阵、事件契约和 `apps/web/src/routes.tsx` 单 Owner 串行修改。
4. 真实硬件、目标训练环境、稳定部署和公网媒体入口缺证据时，保持 `BLOCKED` 或 `NOT RUN`，不得升级为通过。
5. 每个实施切片必须有 FR、依赖、实现位置、测试命令、证据、风险和回滚点，并通过 `make check` 后再进入下一模块。

## 当前结论

当前是“软件底座较完整、V7.1 收官未完成”的状态：Episode/视频/Processing、标注、QC、Lineage、权限具备局部闭环；统一多格式语义接入、默认帧级 LeRobot 导出、真实 Golden Path、训练消费、Badcase 回流、部署/媒体/恢复、硬件 Pilot 仍需补证据或实现。
