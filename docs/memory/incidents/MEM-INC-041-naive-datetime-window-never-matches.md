### MEM-INC-041 | 时间窗聚合用 naive datetime，SQLite 上永远查不到数据

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-11-30`
- **适用范围**：项目 `DDP` | 环节 `Token 预算巡检 / SQL 时间窗` | 批次/资产 `V61-019` | 密级 `INTERNAL`
- **核心结论**：SQLite 把 `timestamptz` 存成 ISO 文本，比较是**字符串比较**。用 naive `datetime`（无时区）做窗口边界时，`'2026-11-01 00:00:00'` 与 `'2026-11-25 12:00:00+00:00'` 的字符串序与时间序不一致，结果是**永远不命中**——聚合返回 0，预算判定为 OK，告警永不触发。
- **关键依据与细节**：
  - 现象：`monthly_tokens` 聚合恒为 0，`evaluate_token_budget` 判 `OK`，巡检 `emitted=0`；PostgreSQL 上同样代码正常。
  - 根因：`now.astimezone(UTC).replace(day=1, ...)` 本身带时区，但若窗口边界与列值任一为 naive，SQLite 的文本比较就退化。
  - 修复：窗口两端都用 `now.astimezone(UTC)` 派生的**带时区**值；边界用 `>= start AND <= end`。
  - 为什么单测没挡住：领域层 `evaluate_token_budget` 的测试直接构造 `BudgetUsage`，**不经过** SQL 聚合。
- **影响与后续动作**：任何"按时间窗聚合"的 SQL 都必须用 UTC-aware datetime；跨方言测试（SQLite + PostgreSQL）是唯一可靠手段。

#### 工程扩展字段

- **check_ref**：`backend/tests/api/test_token_budget_alerts.py::test_sweep_emits_once_per_window`
- **recurrence**：`1`
- **tags**：sqlite,datetime,timezone,sql-window,silent-zero
