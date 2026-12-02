### MEM-INC-043 | 环境变量名写错导致「无法注册」，且 TestClient 全绿掩盖了它

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-12-02`
- **适用范围**：项目 `DDP` | 环节 `部署配置 / 认证 / 公网接入` | 批次/资产 `V61-AUTH 线上登录注册` | 密级 `INTERNAL`
- **核心结论**：线上「无法注册 / 无法登录」不是单一故障，而是 **4 个独立问题叠加**，每一个都会让前端显示同一句「无法连接服务」。修一个、测一个、再报下一个，导致排查拖了很久。必须**逐层用真实请求验证**，而不是看到一处修复就宣布完成。
- **关键依据与细节**：
  - **① 注册开关变量名写错**：真实字段 `auth_allow_registration` 对应 `DDP_AUTH_ALLOW_REGISTRATION`；误写成 `DDP_AUTH_ALLOW_SELF_REGISTRATION`，pydantic-settings 对未知变量**静默忽略**，`/auth/config` 仍返回 `registration_open:false`。
  - **② CORS 变量名**：真实为 `DDP_CORS_ALLOWED_ORIGINS`，误写成 `DDP_CORS_ORIGINS` 同样被静默忽略，预检返回 400。
  - **③ CSP `connect-src` 写死旧隧道域名**：`_headers` 里硬编码了上一个 Quick Tunnel 域名，换域名后浏览器直接拦截 `fetch`（Console 报 CSP，而非网络错误）。
  - **④ 域名 NS 从未切到 Cloudflare**：`ddp.online` 在 `.online` 注册局返回 NXDOMAIN，命名隧道与 DNS 记录创建成功也无法公网解析；把 `runtime-config.json` 指向它会让线上站点**当场失联**。
  - **为什么 TestClient 没发现**：API 测试直接构造 `Settings`/依赖覆盖，**不经过环境变量加载**，变量名写错在测试里完全不可见。
  - **调试陷阱**：在 bash 里把 `{"email":..,"password":..}` 内联进命令行会触发**花括号展开**，JSON 被拆成多个 `-d`，后端返回 422，看起来像后端故障。必须先放进变量。
  - **本地 DNS 陷阱**：本机代理会把任意域名解析到 `198.18.x.x`（fake-IP），`dig @1.1.1.1` 也被劫持；判断真实解析必须用 DoH（`cloudflare-dns.com/dns-query`）。
- **影响与后续动作**：
  - 任何新增的 `DDP_*` 环境变量，改完后必须用 `scripts/e2e_auth_smoke.sh` 打**真实运行进程**验证，不能只信单测。
  - 改公网后端地址前，先用 DoH 确认域名真的可解析，再推 `runtime-config.json`。
  - launchd plist 用 heredoc 创建时务必写结尾 `EOF`，创建后用 `launchctl list | grep` 确认服务**真的加载**，不要凭「命令没报错」就宣布常驻。
  - 外部阻塞（需在注册商处把 `ddp.online` 的 NS 改为 Cloudflare 分配值）：本机无法代做。

#### 工程扩展字段

- **check_ref**：`scripts/e2e_auth_smoke.sh`
- **recurrence**：`1`
- **tags**：deployment,env-var,cors,csp,dns,launchd,silent-failure,false-negative
