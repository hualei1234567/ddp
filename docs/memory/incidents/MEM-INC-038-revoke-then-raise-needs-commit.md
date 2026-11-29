### MEM-INC-038 | "先吊销再抛错"必须显式 commit，否则回滚等于没做

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：v1.0 | 替代旧版：无 | 生效时间：2026-11-29
- **适用范围**：项目 DDP | 环节 认证 / 事务边界 | 密级 内部
- **核心结论（1-3句话说清是什么、定什么）**：
  `get_session` 在异常路径会 `rollback()`。任何"写入安全副作用后立刻抛业务异常"
  的分支（例如检测到刷新令牌复用、需吊销整族）都必须在 `raise` **之前**显式
  `commit()`，否则吊销被回滚，攻击者的旧令牌仍然可用。
- **关键依据与细节（数据、实验、试采或排障事实）**：
  - 复现：刷新令牌复用检测返回 401 `refresh_token_reused`，但紧接着用轮换出的
    新令牌刷新仍然 200——族并没被吊销。
  - 原因：`revoke_family` 只 `flush`，异常冒泡触发会话回滚。
  - 修复：在三条"吊销后抛错"的路径（复用、账号不存在、账号停用）都补
    `uow.commit()`；测试 `test_refresh_rotates_and_detects_reuse` 覆盖。
- **影响与后续动作**：所有"安全事件 + 拒绝"分支统一遵循该顺序；审查清单加一条。

---

#### 工程扩展字段

- **check_ref**：`backend/tests/api/test_auth_api.py::test_refresh_rotates_and_detects_reuse`
- **recurrence**：1
- **tags**：认证, 事务, 刷新令牌, 安全
