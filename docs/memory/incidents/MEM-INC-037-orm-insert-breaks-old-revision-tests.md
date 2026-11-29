### MEM-INC-037 | ORM 新增可空列会打爆旧版本迁移测试

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：v1.0 | 替代旧版：无 | 生效时间：2026-11-29
- **适用范围**：项目 DDP | 环节 数据库迁移 / 测试 | 密级 内部
- **核心结论（1-3句话说清是什么、定什么）**：
  给 ORM 模型新增**可空**列后，`session.add(Model(...))` 仍会把该列以 `NULL`
  写进 INSERT；在"只升级到旧 revision"的迁移测试里就会报
  `table X has no column named Y`。迁移测试造数必须走 Core `insert(Model.__table__)`
  只写当时已存在的列。
- **关键依据与细节（数据、实验、试采或排障事实）**：
  - 实测：`session.add(User(id=..., display_name=...))` 生成
    `INSERT INTO users (id, display_name, email, password_hash, locked_until, last_login_at) ...`
    —— 可空无默认列被显式写成 NULL，带 server_default 的列走 RETURNING。
  - 对照：Core `insert(User).values(id=..., display_name=...)` 只生成两列。
  - 添加 0089 后，6 个历史迁移测试同时失败（calibration guards / ai token usage /
    honeypot / webhook outbox / training evidence / ai suggestions）。
  - 仓库早有同类先例：`test_calibration_target_guards_migration` 对 `Project`
    就是用 Core INSERT，并写了注释说明原因。
- **影响与后续动作**：统一封装 `tests/migrations/user_fixtures.insert_user`，
  后续任何给 `users` 加列都不会再连带旧 revision 测试。

---

#### 工程扩展字段

- **check_ref**：`backend/tests/migrations/test_auth_credentials_migration.py::test_auth_credentials_migration_round_trip`
- **recurrence**：1
- **tags**：sqlalchemy, alembic, 迁移测试, ORM
