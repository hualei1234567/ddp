### MEM-INC-040 | 领域层 `FrameLocator.asset_id` 是字符串，与条目里的 UUID 比较永远不相等

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-11-30`
- **适用范围**：项目 `DDP` | 环节 `数据集导出 / 领域层边界` | 批次/资产 `V61-006 图像观测投影` | 密级 `INTERNAL`
- **核心结论**：`FrameLocator` 属于 `data-platform` 纯数据层，**不依赖 UUID 类型**，`asset_id` 是 `str`；而 `DatasetItem.raw_asset_ids` 是 `UUID` 元组。直接 `frame.asset_id in frozenset(item.raw_asset_ids)` 恒为 `False`，导出静默少掉全部观测——产物"成功"但 `meta/observations.jsonl` 不存在。
- **关键依据与细节**：
  - 现象：导出任务 `PUBLISHED`、无报错，但对象存储里没有观测文件；`info.json` 的 `observation_count` 为 0。
  - 根因：`str("0196...") in {UUID("0196...")}` → `False`（类型不同，不是值不同）。
  - 修复：比较前统一 `str(asset_id) for asset_id in item.raw_asset_ids`。
  - 为什么单测没挡住：投影单测直接构造 `FrameLocator` 并调用投影函数，**不经过**"条目 → 源"的过滤分支。
- **影响与后续动作**：领域层与纯数据层之间传递 ID 时，**类型必须显式对齐**（要么都用 str，要么都在边界转换）。导出链路新增过滤条件时，必须有一条"有帧 → 产物存在"的端到端断言。

#### 工程扩展字段

- **check_ref**：`backend/tests/api/test_export_observations.py::test_export_writes_observation_index_from_video_frames`
- **recurrence**：`1`
- **tags**：export,domain-boundary,uuid,type-mismatch,silent-failure
