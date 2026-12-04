# 唯一部署环境运行态验收报告（2026-12-04）

## 1. 范围与版本

- 验收范围：唯一部署前端 `https://ddp-web.pages.dev/`；前端运行时配置指向的 API `https://asked-inn-encoding-string.trycloudflare.com`。
- 验收时间：2026-12-04（UTC-08 约 05:58–06:00）。
- API 版本证据：`GET /health` 返回 `{"status":"ok","service":"DDP","version":"0.2.0","env":"local"}`；`GET /api/v1/platform/meta` 返回 `phase: "8"`，模块含 `episodes`、`annotation`、`data-platform` 等。
- 约束：仅执行 GET/HEAD/OPTIONS 只读探测；未注册、登录、上传、创建、更新、删除、状态流转或发送机器人控制命令；未启动本地服务，未运行本地 pytest。

## 2. 测试命令与真实结果

### 2.1 前端与运行时配置

| 检查 | 命令/证据 | 结果 |
|---|---|---|
| 前端可达 | `curl -I -L --max-time 20 https://ddp-web.pages.dev/` | **PASS**，HTTP 200，Cloudflare，CSP/安全响应头存在 |
| 前端资源 | `GET https://ddp-web.pages.dev/` | **PASS**，返回 `static/index-BOpP7XR_.js` |
| 运行时 API 配置 | `GET https://raw.githubusercontent.com/hualei1234567/ddp/main/apps/web/runtime-config.json`（由前端脚本配置的回退源） | **PASS**，`apiBase` 为 `https://asked-inn-encoding-string.trycloudflare.com` |
| API 健康 | `GET {apiBase}/health` | **PASS**，HTTP 200；状态 `ok`，但 `env` 为 `local`（见缺陷） |
| 平台元数据 | `GET {apiBase}/api/v1/platform/meta` | **PASS**，HTTP 200；版本 `0.2.0`、阶段 `8` |
| OpenAPI | `GET {apiBase}/openapi.json` | **PASS**，HTTP 200，OpenAPI 3.1；部署契约包含项目、Episode、video-frames、annotation、媒体播放等路径（共 303 paths） |

### 2.2 项目 / Episode / 媒体 / 标注 / 帧时间轴

未提供可复用的已登录浏览器会话或访问令牌，因此不伪造身份，不执行注册/登录。以下请求均为只读匿名探测，真实结果为统一鉴权拒绝：

| 能力 | 请求 | 真实结果 |
|---|---|---|
| 项目列表 | `GET /api/v1/projects` | **BLOCKED（鉴权）**，HTTP 401，`error.code=not_authenticated` |
| Episode 列表 | `GET /api/v1/projects/nonexistent/episodes` | **BLOCKED（鉴权）**，HTTP 401，`error.code=not_authenticated` |
| 原始媒体列表 | `GET /api/v1/projects/nonexistent/raw-assets` | **BLOCKED（鉴权）**，HTTP 401，`error.code=not_authenticated` |
| 标注任务 | `GET /api/v1/projects/nonexistent/annotation-tasks` | **BLOCKED（鉴权）**，HTTP 401，`error.code=not_authenticated` |
| Episode 帧时间轴 | `GET /api/v1/projects/nonexistent/episodes/nonexistent/video-frames` | **BLOCKED（鉴权）**，HTTP 401，`error.code=not_authenticated` |
| Episode 相机流 | `GET /api/v1/projects/nonexistent/episodes/nonexistent/camera-streams` | **BLOCKED（鉴权）**，HTTP 401，`error.code=not_authenticated` |
| 资产搜索 | `GET /api/v1/projects/nonexistent/assets/search` | **BLOCKED（鉴权）**，HTTP 401，`error.code=not_authenticated` |
| 血缘图 | `GET /api/v1/projects/nonexistent/lineage/graph` | **BLOCKED（鉴权）**，HTTP 401，`error.code=not_authenticated` |
| 媒体播放方法 | `OPTIONS /api/v1/projects/nonexistent/media-assets/nonexistent/playback` | **PASS（方法发现）**，HTTP 405，`Allow: POST`；未发送 POST，未触发播放或写入 |

### 2.3 API 错误状态

| 检查 | 真实结果 |
|---|---|
| 无认证项目访问 | HTTP 401，结构化 `{"error":{"code":"not_authenticated","message":"本地 Header 认证未启用","request_id":"..."}}`，**PASS** |
| 当前用户接口 `GET /api/v1/me` | HTTP 401，结构化 `not_authenticated`，**PASS（错误态）** |
| 不存在的 Episode 路径（匿名） | HTTP 404 `{"detail":"Not Found"}`，**PASS（路由错误态；未宣称资源存在）** |
| 媒体播放 GET/OPTIONS | HTTP 405，`Allow: POST`，**PASS（方法错误态）** |
| 正式域名连通性 | `GET https://api.ddp.online/health` 在当前网络返回 `SSL_ERROR_SYSCALL`，**BLOCKED**；该地址不是前端当前运行时 `apiBase` |

## 3. 通过 / 失败 / 未执行清单

### 通过（VERIFIED）

- 部署前端 HTTPS 首页可达（HTTP 200）。
- 前端运行时配置可解析 API 地址。
- API `/health`、`/api/v1/platform/meta`、`/openapi.json` 可达并返回结构化数据。
- 项目/Episode/媒体/标注/帧时间轴/血缘相关路由在部署契约中存在。
- 匿名鉴权错误、404、405 错误体及 request_id/Allow 行为可观察。
- 全程无写操作、无生产数据变更、无机器人控制命令。

### 失败 / 缺陷

- **FAIL/风险：** `/health` 返回 `env: "local"`，而运行地址为公网 Quick Tunnel；部署环境标识与真实部署语义不一致，可能导致监控、审计和发布门禁误判。
- **FAIL/风险：** `api.ddp.online` HTTPS 当前 `SSL_ERROR_SYSCALL`；正式域名不可作为运行态访问入口。

### 未执行（NOT RUN）/环境阻塞（BLOCKED）

- **BLOCKED：** 无已登录会话/令牌，不能读取真实项目、Episode、媒体资产、标注记录、帧时间轴数据或下载播放 URL。
- **BLOCKED：** 不能验证项目隔离、越权拒绝、媒体字节可播放、帧 `frame_object_ref/frame_hash` 血缘、标注提交/审核链路。
- **NOT RUN：** 任何写操作（登录注册、上传、创建/更新/删除、状态动作、标注提交、播放 POST）；按“不得修改部署数据”约束主动不执行。
- **NOT RUN：** 本地 pytest、本地服务、staging/production 分层验证；按用户约束主动不执行。

## 4. 缺陷与风险

1. `env=local` 暴露在公网健康响应中（P1 配置/可观测性风险）：请修正部署环境变量并重新部署后复验 `/health`。
2. 正式 API 域名 TLS 不可达（P1 发布入口风险）：修复证书/DNS/隧道后重新验证；Quick Tunnel 域名重启会变化，不能作为稳定发布地址。
3. 由于没有已登录会话，本报告不能证明数据读路径和权限隔离通过；不得将契约存在或匿名 401 当作业务链路通过。

## 5. 验收结论与放行决定

**结论：PARTIAL / BLOCKED，不允许进入下一阶段。**

原因：基础部署可达、健康/元数据/契约及错误态已 VERIFIED；但项目、Episode、媒体、标注、帧时间轴的真实数据验收均因无已登录会话 BLOCKED，且公网健康环境标识错误、正式域名 TLS 不可用。解除阻塞条件：提供已授权的只读部署会话（或短期只读令牌），修复 `env` 与正式域名 TLS 后，重新执行上述读路径、跨项目隔离、媒体播放和帧血缘验收。

## 6. 补充验收（已授权只读运维令牌，2026-12-04）

本节仅记录令牌授权后的只读 GET/HEAD 及一次媒体播放地址生成请求；令牌本身不写入仓库、不写入报告。未执行任务领取、指派、取消、提交、审核、删除或其他状态变更。

- `GET /api/v1/me`：HTTP 200，身份为平台管理员；
- `GET /api/v1/projects`：HTTP 200，主项目可读取，项目隔离随机 ID 返回 HTTP 404；
- 主项目 Episode、原始资产、标注任务、批次、分配、提交、任务一致性接口：HTTP 200；
- `GET /api/v1/episodes/{episode_id}/lineage` 与项目血缘图：HTTP 200，真实 RAW_ASSET、DATA_SOURCE_IMPORT、EPISODE、DATASET_VERSION 节点及边可读取；
- 真实完成 Episode 的 `frame_count=360`，但 `GET /video-frames?offset=0&limit=3` 返回 `total_frames=0`、`items=[]`，部署帧时间轴仍未闭环；
- `GET /camera-streams` 返回 3 路流，但 `stream_path` 主机为 `localhost`，部署浏览器无法直接访问；
- 媒体播放地址生成接口返回 HTTP 200、`video/mp4`、900 秒有效期，但返回地址主机仍为 `localhost`，从当前部署验收环境读取媒体字节返回 HTTP 404；
- `/health` 与 `/platform/meta` 仍返回 `env=local`，`api.ddp.online` 仍为 TLS `SSL_ERROR_SYSCALL`。

补充结论：鉴权、项目读取、真实 Episode/标注/血缘读取已解除原登录阻塞；真实视频字节、服务端帧时间轴、部署环境标识和正式域名 TLS 仍为 `PARTIAL/BLOCKED`，不得宣称非硬件全链路完成。
