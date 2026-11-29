### MEM-INC-039 | `/me` 少一个字段就让登录闸门判定「未登录」

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-11-30`
- **适用范围**：项目 `DDP` | 环节 `认证 / 前后端契约` | 批次/资产 `GET /api/v1/me` 与前端 `parseUserAccount` | 密级 `INTERNAL`
- **核心结论**：前端用同一个严格解析器消费 `/api/v1/me` 与 `/api/v1/users`。后端 `/me` 少返回 `created_at` 时，解析抛错被 `fetchCurrentUser` 的 `catch` 吞掉并返回 `null`，登录闸门据此判定"未登录"→ 页面永远停在登录页，**即使令牌与 `/me` 请求本身都是 200**。
- **关键依据与细节**：
  - 现象：本地 E2E 10 条用例全部停在登录页；`localStorage` 里有令牌，`fetch("/api/v1/me")` 手工调用返回 200。
  - 根因：`CurrentUserOut` 加了 email/status/version/last_login_at，但漏了 `created_at`；`parseUserAccount` 对它调 `readString`。
  - 为什么没被单测挡住：组件测试的 `/me` 夹具**自带** `created_at`（按 `/users` 的形状写），夹具与真实响应不一致。
  - 排查顺序也踩了坑：先怀疑运行时配置把本地请求打到公网（确实存在，已用 `VITE_DISABLE_RUNTIME_CONFIG` 修），改完仍然失败才定位到字段漂移。
- **影响与后续动作**：
  - `/me` 必须与 `/users` 的账号视图同形；后端测试断言 `created_at` 存在。
  - E2E/组件测试的 `/me` 夹具必须抄真实响应，不得手工"补全"字段。

#### 工程扩展字段

- **check_ref**：`backend/tests/api/test_current_user_api.py::test_returns_authenticated_member`
- **recurrence**：`1`
- **tags**：auth,contract-drift,frontend-parser,e2e
