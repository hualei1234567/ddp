# 媒体端点与 Quick Tunnel 治理验收（2026-12-05）

## 1. 范围与版本

- 角色：QA / DevOps；本次只增加 `docs/testing/**` 下的只读门禁与证据，不修改业务代码、配置、数据库、部署和生产数据。
- 运行前端：`https://ddp-web.pages.dev/`。
- 运行时配置：`https://raw.githubusercontent.com/hualei1234567/ddp/main/apps/web/runtime-config.json`。
- 本次解析到的 API：`https://insert-favorites-calibration-bluetooth.trycloudflare.com`（Quick Tunnel，临时地址）。
- API 版本证据：`GET /health` 返回版本 `0.2.0`、`env=local`；`GET /api/v1/platform/meta` 返回阶段 `8`。
- 工作区包含其他会话未提交改动；本任务不覆盖、不暂存、不提交这些改动。详见任务执行时的 `git status --short --branch` 记录。

## 2. 新增的本机可执行门禁

文件：`docs/testing/evidence/2026-12-05-media-endpoint/check_media_endpoint.sh`

门禁保持只读，且不重启 Quick Tunnel：

1. 拉取并解析 `runtime-config.json`，要求 `apiBase` 为 HTTPS，拒绝 `localhost`、`127.0.0.1`、`::1` 及 `*.localhost`。
2. 将 `*.trycloudflare.com` 明确标记为 `BLOCKED/FAIL`（应急/演示路径，不可作为稳定发布证据），但仍继续探测以保存诊断证据。
3. 对 `/health`、`/api/v1/platform/meta`、`/openapi.json` 执行 HTTP 200 和 JSON 可解析检查。
4. `/health.env` 仅允许 `staging`、`production` 或 `demo`；公网 Quick Tunnel 返回 `local` 或未知值时失败，避免监控和发布门禁误判。
5. 检查正式入口（默认 `https://api.ddp.online/health`，可由 `DDP_CANONICAL_API_URL` 指定）是否可达。
6. 只有调用者显式提供 `DDP_MEDIA_URL` 时才检查真实媒体 URL 的 Range 请求和 `video/*`/`audio/*` Content-Type；没有授权 URL 时输出 `NOT RUN`，不伪造媒体结论。
7. 退出码：`0=PASS`；`1=BLOCKED/FAIL`（loopback、临时入口、环境标识或正式入口失败）；`2=PARTIAL`（基础端点通过但媒体字节未执行）。

执行方式：

```bash
bash -n docs/testing/evidence/2026-12-05-media-endpoint/check_media_endpoint.sh
bash docs/testing/evidence/2026-12-05-media-endpoint/check_media_endpoint.sh
# 只有取得经授权的真实预签名 URL 后，才允许执行：
DDP_MEDIA_URL='<短期预签名 URL>' \
  bash docs/testing/evidence/2026-12-05-media-endpoint/check_media_endpoint.sh
```

> `DDP_MEDIA_URL` 不得写入仓库、Shell 历史或报告；报告只记录状态码、Content-Type、主机是否 loopback、过期时间和证据文件哈希。

## 3. 媒体端点治理口径

| 层 | 允许用途 | 门禁 |
|---|---|---|
| 内部 `DDP_S3_ENDPOINT` | Worker/服务端访问 MinIO | 只能用于内部网络；不能直接返回给浏览器 |
| 公网 `DDP_S3_PUBLIC_ENDPOINT` | 预签名 URL 的浏览器入口 | 必须是可解析的 HTTPS 公网主机；非本地环境拒绝 loopback；必须验证 HEAD/GET/Range、Content-Type、TTL、CORS/CSP |
| Quick Tunnel | 临时演示/应急排障 | 每次重启均视为地址变更；必须同步运行时配置、API CORS、CSP、媒体入口并重跑门禁；不能标记为 staging/production |
| Named Tunnel/custom domain | 稳定运行入口 | 需 DNS、TLS、Cloudflare Token/Secrets、发布批准；在这些前置完成前保持 `PARTIAL/BLOCKED` |

媒体成功标准不是“API 返回 200”，而是从部署浏览器读取到真实字节：

- URL 主机非 loopback，且 HTTPS 证书/链有效；
- `GET` 返回可读字节，`Range: bytes=0-1023` 返回 `206`（服务端明确不支持 Range 时需有批准的替代证据）；
- `Content-Type` 与真实文件一致（MP4 为 `video/mp4`），不能只看扩展名；
- 签名 TTL、过期 URL 失败、资产状态（仅允许的可下载状态）、项目隔离和审计脱敏均有证据；
- 浏览器 CSP `media-src`、API CORS 与实际入口一致，不能通过放宽到任意来源规避失败。

## 4. 本次测试命令与真实结果

### 4.1 门禁脚本

命令：

```bash
bash -n docs/testing/evidence/2026-12-05-media-endpoint/check_media_endpoint.sh
```

结果：`PASS`，退出码 `0`。

命令：

```bash
bash docs/testing/evidence/2026-12-05-media-endpoint/check_media_endpoint.sh
```

真实输出要点：

- `BLOCKED/FAIL`：当前 `apiBase` 为 `insert-favorites-calibration-bluetooth.trycloudflare.com` Quick Tunnel；
- `PASS`：`/health`、`/api/v1/platform/meta`、`/openapi.json` 均 HTTP 200 且 JSON 可解析；
- `BLOCKED/FAIL`：`/health env=local`，与公网运行语义不一致；
- `BLOCKED/FAIL`：`https://api.ddp.online/health` TLS 连接 `SSL_ERROR_SYSCALL`，HTTP `000`；
- `NOT RUN`：未提供授权的真实 `DDP_MEDIA_URL`，因此没有声称视频字节、Range、TTL 或过期行为通过；
- 脚本退出码 `1`，总结果为 `BLOCKED/FAIL`。

### 4.2 部署首页与运行时配置只读探测

命令：

```bash
curl -sS -L --max-time 20 -D - https://ddp-web.pages.dev/ -o /tmp/ddp-web-home.html
curl -sS --max-time 20 -D - \
  https://raw.githubusercontent.com/hualei1234567/ddp/main/apps/web/runtime-config.json \
  -o /tmp/ddp-runtime-config.json
```

结果：

- 首页 HTTP `200`，Cloudflare HTTPS 响应头存在；`Content-Security-Policy` 当前允许 `*.trycloudflare.com`、`api.ddp.online`，并额外允许 `http://localhost:8000`，应在稳定入口修复后按最小来源重新核对；
- `runtime-config.json` HTTP `200`，当前 `apiBase` 为 Quick Tunnel 临时域名，配置中的注释也承认“重启会变”；
- API `/health` HTTP `200`，内容为 `status=ok`、`version=0.2.0`、`env=local`；
- API `/api/v1/platform/meta` HTTP `200`，阶段 `8`；
- API `/openapi.json` HTTP `200`，OpenAPI `3.1.0`。

## 5. 通过 / 失败 / 未执行清单

### 通过（VERIFIED）

- 门禁脚本语法有效，且能在当前运行态识别并阻断临时公网入口与错误环境标识。
- 当前 Quick Tunnel 的健康、平台元数据和 OpenAPI 只读端点可达并返回合法 JSON。
- 部署首页 HTTPS 可达；运行时配置可读取并可解析。
- 本次没有注册、登录、上传、创建、更新、删除、迁移、发布、重启隧道或机器人控制操作。

### 失败 / 缺陷（FAIL）

1. 当前运行入口仍为 Quick Tunnel，重启会改变域名；不能作为稳定 staging/生产入口。
2. `/health` 暴露 `env=local`，公网运行语义、监控和发布门禁可能误判。
3. `api.ddp.online` 当前 TLS 握手 `SSL_ERROR_SYSCALL`；正式入口不可用。
4. 首页 CSP 仍包含 `http://localhost:8000`，稳定公网发布前应移除不必要的 loopback 来源，并与实际 API/媒体域名重新对齐。

### 未执行 / 环境阻塞

- `NOT RUN`：没有在本报告中使用授权预签名 URL 读取媒体真实字节，故 HEAD/GET/Range、`video/mp4`、TTL 和过期失败均未验证。
- `BLOCKED`：没有执行跨项目媒体访问、资产状态下载、签名 URL 审计脱敏验证；需要授权的只读账号和两个项目/资产样本。
- `BLOCKED`：staging SSH 主机、Secrets、DNS/TLS 和发布批准未提供，不能把本机或 Quick Tunnel 结果替代 staging。
- `BLOCKED`：无真实机器人硬件，不能执行硬件采集、设备格式、同步或 Pilot 验收。

## 6. Quick Tunnel 失效检测与恢复清单

### 6.1 失效判定（只读）

每次前端访问异常、隧道进程重启或域名变化后，按顺序执行：

1. 保存当前 `runtime-config.json` 原文和 SHA-256（不得包含令牌）。
2. 运行本目录门禁脚本，记录配置 URL、API 主机、HTTP 状态码、`/health.env` 和退出码。
3. 从首页重新读取 CSP，确认 `connect-src` 与 `media-src` 覆盖当前入口且未依赖 loopback。
4. 用授权只读会话请求一个已知资产的播放地址；只检查地址主机、HEAD/Range、Content-Type 和过期，不提交业务写操作。
5. 若 API 200 但媒体 URL 是 `localhost`/`127.0.0.1`、媒体 GET 404、TLS 失败或 Range/Content-Type 不正确，状态必须为 `BLOCKED`，不得刷新页面或改前端断言掩盖问题。

### 6.2 恢复（需单独批准，不由本次 QA 执行）

1. **优先恢复稳定入口：** 配置 Named Tunnel/custom domain，完成 DNS、TLS、Secrets、API CORS、CSP 和显式公网 S3 endpoint；发布前由运维确认批准窗口。
2. **临时 Quick Tunnel 恢复：** 由被授权运维重启隧道并取得新域名；更新运行时配置后清理 CDN 缓存，按第 6.1 节重跑 API、CSP 和媒体检查。每次变更需保存旧配置哈希和新配置哈希。
3. **恢复失败：** 立即撤回前端对新域名的引用，恢复上一份“可达且已验证”的运行时配置；不能将旧签名 URL 当作恢复证据，必须重新生成并验证 TTL。
4. **回滚边界：** 只回滚应用构建/运行时入口，不删除 Raw 对象、不修改业务状态、不执行生产迁移；代码问题走 `git revert`，部署问题走历史构建或经批准的配置回退。

## 7. 放行结论

**阶段 3 媒体与 Quick Tunnel 治理：PARTIAL / BLOCKED，不允许进入下一阶段。**

已完成可复用的本机只读失效门禁和恢复清单，但当前仍有 Quick Tunnel 临时入口、`env=local`、正式域名 TLS 失败、CSP loopback 来源和真实媒体字节未验证。解除条件为：稳定 HTTPS API/媒体入口或经批准的临时演示窗口、正确的非 `local` 环境标识、已对齐的 CORS/CSP、授权真实媒体 URL 的 GET/Range/Content-Type/TTL/过期证据，以及跨项目隔离证据。staging 与真实硬件仍保持 `BLOCKED`，不得以本机结果升级状态。
