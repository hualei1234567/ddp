# 会话状态快照

> 更新时间：2026-11-29 22:45（V61-AUTH 账号体系）｜仓库 `DataPlatform`｜分支 `feat/auth-password-login`
> 上一版：2026-11-29 05:40（`867ca7ab`）

## 本轮主题：账号密码登录 + 用户权限完整化

| 项 | 值 |
|---|---|
| 基线 | `main` = `867ca7ab` |
| 迁移 | **0089** 已应用到生产库（`alembic_version=0089`） |
| 契约 | **1.43.0 / 286 路径**（新增 9 条 `/auth/*`、`/users/*`） |
| 记忆卡 | **52 张 ACTIVE**（新增 MEM-INC-037/038/039） |
| 公网 | `https://ddp-web.pages.dev` 登录页正常；`/api/v1/auth/config` → `bootstrap_token_required: true` |
| ADR | **0052 scrypt 密码哈希** |

## 新增能力

**后端**
- `POST /api/v1/auth/register|login|refresh|logout|password`、`GET /auth/config`
- `GET/POST /api/v1/users`、`GET/PATCH /users/{id}`、`POST /users/{id}/password-reset`
- scrypt 密码哈希（N=2^15,r=8,p=3）、账号锁定（5 次/15 分钟）、
  刷新令牌轮换 + 复用检测整族吊销、改密/重置吊销全部会话
- 首次初始化：系统无密码账号时第一个注册者为 admin；可配 `DDP_AUTH_BOOTSTRAP_TOKEN`
- `/me` 增加 email/status/version/last_login_at

**前端**
- `AuthProvider` + `AuthGate`：未登录只渲染登录页，不再出现「加载失败」
- 登录/注册/运维令牌三 Tab 登录页；连接设置可手填后端地址
- 401 单飞自动续期（访问令牌 60 分钟，刷新令牌 30 天）
- 「账号与权限」页（`/users`，仅管理员）
- **运行时 API 基址**：优先 `apps/web/runtime-config.json`，其次 `VITE_API_BASE`，
  再其次本机覆盖——Quick Tunnel 换域名不必重建前端

## 关键事实（交接必读）

1. **公网「加载失败」的根因是 Quick Tunnel 换域名**，不是后端故障。隧道重启后
   新域名已写入 `apps/web/runtime-config.json`；前端下一次 Pages 构建后即可自动跟随。
2. **ORM 新增可空列会让旧 revision 迁移测试整片失败**（MEM-INC-037）——
   迁移测试造数必须用 `tests/migrations/user_fixtures.insert_user`。
3. **"先吊销再抛错"必须显式 commit**（MEM-INC-038）——`get_session` 异常即回滚。
4. 认证桶限流只豁免 `GET /api/v1/auth/config`，其余路径照常按 IP 计数。
5. `users.platform_role` 已落库；但授权判定仍读令牌声明（同源），
   改角色会吊销刷新令牌，最长 60 分钟后旧令牌失效。
6. **`/me` 必须与 `/users` 的账号视图同形**（MEM-INC-039）：少一个
   `created_at` 就会让前端解析抛错、登录闸门判定"未登录"。
7. **本地 E2E 必须设 `VITE_DISABLE_RUNTIME_CONFIG=1`**（run-local-stack.sh 已设），
   否则运行时配置会把请求打到公网生产后端。
8. CI 的 E2E 期望 **11 passed / 2 skipped**；本地 `npm run e2e:local` 可完整复现。

## 未闭合项（如实标注）

| 项 | 状态 |
|---|---|
| ~~公网前端重建~~ | `VERIFIED`：`main`=`6eb13bed` 已推送，Pages 自动构建完成（bundle `index-Ibqt2bef.js`），公网页面为登录页、无「加载失败」 |
| V61-006 投影接入导出链路 / V61-016 Episode 恢复 / V61-019 告警投递 / V61-023 上传门禁 | `MISSING` |
| V61-009 全量 200 demos 基准 | `PARTIAL` |
| V61-020 真机 Pilot / V61-025 GPU | `BLOCKED` |
| `www.ddp.online` 自定义域 | `UNVERIFIED` |
