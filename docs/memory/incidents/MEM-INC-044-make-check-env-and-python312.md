### MEM-INC-044 | 本地 make check 受环境污染与 Python 3.12 弃用告警影响

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-12-03`
- **适用范围**：项目 `DDP` | 环节 `后端全量 pytest / make check` | 批次/资产 `无` | 密级 `内部`
- **核心结论（1-3句话说清是什么、定什么）**：测试必须显式固定被断言的 Settings 字段，不能把 `_env_file=None` 当作进程环境隔离；本地 `.env` 中的限流/Adapter 配置会改变测试语义。Python 3.12 下，SQLite 默认 datetime 适配器与锁定版 botocore 的弃用告警会在 `filterwarnings = ["error"]` 下升级为测试失败，必须在测试边界显式适配或精确过滤第三方告警。
- **关键依据与细节（数据、实验、试采或排障事实）**：后端 pytest 收集 `4548` 项，收集阶段约 4 秒；运行到约 7%–9% 时并非死锁，而是先后暴露三类问题：`DDP_TRAINING_ADAPTER_ALLOW_PRIVATE=true` / `DDP_MODEL_ADAPTER_ALLOW_PRIVATE=true` 使 SSRF 测试进入传输层，`DDP_RATE_LIMIT_REDIS_URL` 使“Redis 无 URL 应失败”测试误读配置，Python 3.12 的 `sqlite3` 默认 datetime adapter 与 botocore 1.35.99 的 `datetime.utcnow()` 触发弃用告警。修复测试隔离与兼容边界后，后端全量 pytest `4548` 项完成且通过。
- **影响与后续动作（对工期、成本、质量、SOP、脚本的影响及责任人/截止时间）**：新增测试根配置中的 Python 3.12 SQLite 显式 adapter；对限流和 Adapter 测试显式关闭外部私网开关、固定 memory 后端和空 Redis URL；`scripts/check.sh` 在 Python 3.12+ 使用 coverage.py 的 `sys.monitoring` 核心降低覆盖率运行开销；保留 botocore 精确模块级告警过滤，后续升级 boto3/botocore 后删除该临时兼容项。执行 `make check` 前应确认测试不继承业务 `.env` 的隐式配置。

---

#### 工程扩展字段（必填项见 ARCHITECTURE.md §4.2）

- **check_ref**：`backend/tests/conftest.py`
- **recurrence**：`1`
- **tags**：`pytest,make-check,environment-isolation,python312,sqlite,botocore,warning`
