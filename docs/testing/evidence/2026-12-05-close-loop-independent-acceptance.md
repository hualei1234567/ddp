# 闭环改动独立验收报告（2026-12-05）

## 1. 范围与版本

- 验收角色：QA / DevOps 独立复验。
- 验收范围：后端标注批次/任务/提交绑定、前端工作台来源与 Episode 标识、前端回归、配置门禁、部署首页/API 只读探测、媒体公网入口风险。
- 工作区分支：`fix/annotation-sample-set-pagination`；验收时存在其他会话未提交改动，未覆盖、未暂存、未提交。
- 运行态前端：`https://ddp-web.pages.dev/`。
- 运行时 API 配置：`https://raw.githubusercontent.com/hualei1234567/ddp/main/apps/web/runtime-config.json`，当前 `apiBase=https://insert-favorites-calibration-bluetooth.trycloudflare.com`（Quick Tunnel）。
- 部署 API 版本：`/health` 返回 `version=0.2.0`、`env=local`；`/api/v1/platform/meta` 返回 `phase=8`。
- 约束：本次未执行生产/staging 写操作、迁移、发布、回滚、机器人控制命令；未伪造登录会话或媒体预签名 URL。

## 2. 测试命令与真实结果

### 2.1 后端

```bash
cd backend && .venv/bin/ruff check \
  app/application/annotation/batches.py \
  app/application/annotation/submissions.py \
  app/api/v1/annotation_dependencies.py \
  tests/application/test_annotation_use_cases.py \
  tests/annotation_results_support.py
```

结果：**PASS**，退出码 `0`。

```bash
cd backend && .venv/bin/python -m pytest -q \
  tests/application/test_annotation_use_cases.py \
  tests/api/test_annotation_workflow_api.py
```

结果：**PASS**，退出码 `0`，`29 passed`。

已验证范围：批次 `item_refs` 的快照 ID/项目/Episode 版本校验；提交时 Episode 属于 batch、项目存在且版本匹配 sample_set 快照；生产依赖注入 `SqlEpisodeDirectory`。本次变更未修改 contracts 或迁移。后端来源摘要/Workbench 聚合 API 未新增，不能把服务端绑定校验升级为来源 `REAL` 已闭环。**本次未单独构造 Episode 版本漂移的负向场景，该项标记为 `UNVERIFIED`。**

### 2.2 前端

```bash
cd apps/web && npm test -- --run
```

结果：**PASS**，退出码 `0`；`180 passed | 4 skipped` 个测试文件，`1367 passed | 19 skipped` 个测试（共 1386）。测试过程有既有 React Router future flag、`useLayoutEffect` SSR 等 stderr 警告，无失败断言。

```bash
cd apps/web && npm run typecheck
cd apps/web && npm run lint
cd apps/web && npm run build
```

结果：三项均 **PASS**，退出码 `0`。构建有非阻断警告：主 JS chunk 约 `2,372 kB`，超过 Vite `500 kB` 提示阈值；未将该警告伪报为失败。

前端新增来源解析定向证据：3 个文件共 `31 tests passed`；`UNKNOWN data_source` 原样保留，不伪造 `REAL`。

### 2.3 完整门禁命令

```bash
cd /Users/hualei/vscodeworkspace/ddp
make check
```

首次从 `apps/web` 工作目录执行的结果为 `make: No rule to make target 'check'. Stop.`，退出码 `2`；该次结果标记 **NOT RUN/BLOCKED（工作目录错误）**，不作为业务代码失败。

随后从仓库根目录重新执行，真实退出码为 `1`，首个失败步骤为后端 Ruff：

```text
tests/api/test_cors.py:91:101: E501 Line too long (104 > 100)
make: *** [check] Error 1
```

因此完整 `make check` 为 **PARTIAL/FAIL**，本轮未修改该既有测试以迎合门禁。

### 2.4 配置与部署只读探测

```bash
cd /Users/hualei/vscodeworkspace/ddp
bash -n docs/testing/evidence/2026-12-05-media-endpoint/check_media_endpoint.sh
bash docs/testing/evidence/2026-12-05-media-endpoint/check_media_endpoint.sh
```

脚本语法：**PASS**，退出码 `0`。

媒体端点门禁：**BLOCKED/FAIL**，退出码 `1`，真实输出要点：

- `apiBase` 为 Quick Tunnel 临时域名，明确阻断稳定发布结论；
- `/health`、`/api/v1/platform/meta`、`/openapi.json` 均 HTTP `200` 且 JSON 可解析；
- `/health env=local`，与公网运行语义不一致；
- `https://api.ddp.online/health` TLS `SSL_ERROR_SYSCALL`，HTTP `000`；
- 未提供授权 `DDP_MEDIA_URL`，真实媒体 HEAD/GET/Range/TTL/过期检查为 **NOT RUN**。

部署只读 API：

- `GET https://raw.githubusercontent.com/hualei1234567/ddp/main/apps/web/runtime-config.json`：HTTP `200`，解析到 Quick Tunnel；
- Quick Tunnel `/health`：HTTP `200`，`status=ok` 但 `env=local`；
- `/api/v1/platform/meta`：HTTP `200`，phase `8`；
- `/openapi.json`：HTTP `200`，响应约 `853044` 字节；
- `GET https://ddp-web.pages.dev/`：HTTP `200`，HTML 约 `425` 字节，Cloudflare/HSTS/CSP 等响应头存在；
- `GET https://api.ddp.online/health`：TLS `SSL_ERROR_SYSCALL`，curl 退出码 `35`，HTTP `000`。

当前 CSP 含 `https://*.trycloudflare.com`、`https://api.ddp.online`，同时仍含 `http://localhost:8000`；稳定公网发布前需按最小来源重新核对，不能以放宽 CSP 掩盖媒体入口问题。

## 3. 验收对象状态矩阵

| 验收对象 | 状态 | 证据与边界 |
|---|---|---|
| 后端批次 item_refs 快照/项目/Episode 版本校验 | **VERIFIED（定向）** | Ruff 通过；后端定向 pytest `29 passed`。只证明本地代码/测试，不替代部署写路径。 |
| 提交绑定 batch、项目、sample_set 快照 | **VERIFIED（定向）** | 同上；生产注入 `SqlEpisodeDirectory` 已纳入改动说明。 |
| Episode 版本漂移负向场景 | **UNVERIFIED** | 本次未单独构造版本漂移数据；仅有定向正向/绑定回归证据。 |
| 工作台来源 UI 不把 UNKNOWN 伪装 REAL | **VERIFIED（组件/解析）** | 前端 31 项来源定向测试通过；真实部署来源事实未读取。 |
| Episode code、完整 ID、lineage/version 展示 | **VERIFIED（组件/解析）** | 前端全量测试、typecheck、lint、build 通过；真实部署登录浏览器未取得。 |
| 来源分类 `REAL` 与外部来源实体绑定 | **PARTIAL** | 前端保留未知、后端做绑定一致性校验；当前无 Workbench 聚合来源摘要 API，未证明 HF/设备事实可从部署服务端推导。 |
| 4 路真实视频可播放 | **BLOCKED / NOT RUN** | 没有授权真实预签名 URL；门禁仅证明 API 元数据可达。既有运行态曾返回 localhost 媒体主机；本次未把 Range smoke 当完整媒体闭环。 |
| HEAD、完整 GET、Range、Content-Type、TTL/过期 | **NOT RUN** | 缺少授权媒体 URL；Range smoke 也未执行。 |
| 媒体跨项目隔离、资产状态、审计脱敏 | **BLOCKED / NOT RUN** | 缺少已授权只读会话、两个项目及真实资产；不能用匿名 401 或 fixture 代替。 |
| 任务/批次/分配真实部署状态 | **BLOCKED / NOT RUN** | 无可复用的已登录部署会话/令牌；本地测试不替代部署数据验收。 |
| `REAL` 真实 HF/硬件来源 | **PARTIAL / UNVERIFIED** | `UNKNOWN` 保护与绑定规则通过；本次无服务端来源摘要、HF 真实 Episode 绑定或硬件证据。 |
| 跨项目隔离 | **BLOCKED / NOT RUN（部署）** | 未执行带授权身份的跨项目 404/403、媒体和任务数据探测；不以契约存在代替隔离通过。 |
| Quick Tunnel 失效恢复 | **BLOCKED** | 当前仍为重启换域名的临时隧道；稳定 Named Tunnel、DNS/TLS、Secrets 和恢复演练未提供。 |
| staging | **BLOCKED** | 无可解析 staging SSH 主机、Secrets、发布批准；不执行 SSH/部署/迁移。 |
| 真实硬件 | **BLOCKED** | 无设备与厂商 SDK/ROS 授权；不发送控制命令。 |

## 4. 缺陷与风险

1. **P1 公网入口风险：** Quick Tunnel 每次重启变更域名；当前不能作为稳定 staging/生产入口。
2. **P1 环境标识风险：** 公网 `/health` 返回 `env=local`，可能误导监控、审计和发布门禁。
3. **P1 正式域名风险：** `api.ddp.online` TLS 当前 `SSL_ERROR_SYSCALL`，正式入口不可用。
4. **P1 媒体闭环缺失：** 未取得真实媒体 URL，且既有运行态存在 localhost 媒体地址；4 路视频、字节、Range/TTL/过期均未验收。
5. **P1 权限/数据验收缺口：** 无部署登录会话，任务/批次/分配、来源实体、跨项目隔离和审计脱敏未验证。
6. **P2 完整门禁失败：** 根目录执行 `make check` 首个失败为 `backend/tests/api/test_cors.py:91` 的 Ruff E501；不能把定向命令通过等同完整门禁通过。
7. **P2 构建体积警告：** 主 bundle 超过 500 kB；当前不阻断，但应纳入后续性能治理。

## 5. 通过 / 失败 / 未执行清单

### VERIFIED / PASS

- 后端目标 Ruff：通过。
- 后端标注绑定定向 pytest：29 passed。
- 前端 Vitest：180 文件通过、4 文件跳过；1367 passed、19 skipped。
- 前端 typecheck、lint、build：均退出码 0（构建仅有 chunk 体积警告）。
- 部署首页、Quick Tunnel health/meta/openapi：只读 HTTP 200；仅证明端点可达，不证明业务闭环。
- 媒体门禁脚本语法：通过，并能正确阻断当前运行风险。

### PARTIAL / FAIL

- 来源闭环为 PARTIAL：未知值保护和绑定一致性通过，但无来源摘要聚合 API/部署事实。
- 媒体/Quick Tunnel 门禁为 BLOCKED/FAIL：临时域名、`env=local`、正式 TLS 不可用。
- 完整 `make check` 根目录执行失败：首个失败为 `backend/tests/api/test_cors.py:91` 的 Ruff E501。

### NOT RUN / BLOCKED

- 4 路真实视频、HEAD/完整 GET/Range/Content-Type/TTL/过期；
- 任务/批次/分配部署真实状态；
- 真实 `REAL` HF/硬件来源绑定；
- 跨项目任务、资产、媒体访问隔离；
- 资产状态下载门禁、签名 URL 审计脱敏；
- staging SSH/迁移/部署/发布/回滚；
- 真实硬件格式、同步、采集与控制；
- VLM 真实权重推理和回调闭环。

## 6. 验收结论与下一阶段决定

**结论：PARTIAL / BLOCKED。当前不允许进入 staging/生产发布，也不允许宣称真实视频、来源 REAL、任务状态或跨项目隔离已闭环。**

可以保留的交付证据是：本地后端绑定规则及测试、前端来源/标识状态及回归、可执行媒体失效门禁。进入下一阶段前必须完成：

1. 在仓库根目录执行完整 `make check` 并归档真实退出码、首个失败步骤和全部门禁结果；
2. 提供稳定 Named Tunnel/custom domain、DNS/TLS、正确 `env`、显式公网媒体 endpoint、CORS/CSP 与恢复演练；
3. 提供最小权限的部署只读会话、两个项目和四路真实视频资产，完成任务/批次/分配、来源实体、跨项目 404/403、媒体字节/Range/TTL/过期、资产状态及审计脱敏验收；
4. 提供 staging 主机、Secrets、镜像、发布批准和回滚权限后执行 staging Gate；
5. 提供已批准硬件/SDK/标定/Pilot SOP 后再执行真实设备验收。

回滚点：代码按对应提交 `git revert`；前端恢复上一份可达的运行时配置/历史构建；隧道恢复上一份已验证配置；不删除 Raw 对象、不修改生产数据。
