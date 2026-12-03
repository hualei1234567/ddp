### MEM-INC-045 | 记忆星云上游服务标识漂移导致探活与同步被误判离线

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-12-03`
- **适用范围**：项目 `DDP` | 环节 `记忆星云部署 / check.sh 同步` | 批次/资产 `无` | 密级 `内部`
- **核心结论（1-3句话说清是什么、定什么）**：记忆星云探活必须以当前上游 `server.js` 返回的 `service=dsh-nebula-memory` 为准，不能沿用旧文档中的 `dsh-memory-nebula`。服务本身已启动但标识不匹配时，DDP 同步脚本会误报“服务未运行”并跳过写入。
- **关键依据与细节（数据、实验、试采或排障事实）**：本机启动 `/Users/hualei/deepseek/agent-memory/server.js` 后，`GET http://127.0.0.1:8898/healthz` 返回 `{"ok":true,"ready":true,"service":"dsh-nebula-memory","version":"2.8.1"}`；仓库 `scripts/sync_memory_nebula.py` 原先校验 `dsh-memory-nebula`，因此 `--require-server` 仍返回服务未运行。将探活常量和部署契约更新为当前上游值后，57 张 ACTIVE 卡片同步成功并完成召回预热。
- **影响与后续动作（对工期、成本、质量、SOP、脚本的影响及责任人/截止时间）**：保留独立 launchd 服务 `com.local.memory-nebula`、回环监听和单写进程约束；任何升级上游 agent-memory 时必须先用 `/healthz` 校验 service/version，再同步更新探活测试和部署文档。

#### 工程扩展字段

- **check_ref**：`scripts/sync_memory_nebula.py`
- **recurrence**：`1`
- **tags**：memory-nebula,healthcheck,service-id,launchd,sync,local-service
