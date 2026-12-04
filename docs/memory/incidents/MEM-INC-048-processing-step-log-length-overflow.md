### MEM-INC-048 | 阶段失败日志前缀可能突破步骤列长度

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-12-04`
- **适用范围**：项目 `DDP` | 环节 `处理流水线失败收口` | 批次/资产 `无` | 密级 `内部`
- **核心结论（1-3句话说清是什么、定什么）**：`processing_run_steps.log_summary` 的 1000 字符上限必须应用于完整的“阶段失败：”日志，而不是只裁剪错误摘要后再拼接前缀。失败收口不能因为写入日志列失败而丢失原始 `error_code` / `error_summary`。
- **关键依据与细节（数据、实验、试采或排障事实）**：真实帧唯一键冲突的异常摘要经过 2000 字符错误摘要限制后，再拼接中文失败前缀会超过 1000，导致 Worker 把实际唯一键冲突改报为 `log_summary 超过最大长度 1000`；新增长摘要回归测试并在流水线写入完整日志前再次裁剪。
- **影响与后续动作（对工期、成本、质量、SOP、脚本的影响及责任人/截止时间）**：任何新增持久化日志字段都必须在最终格式化后按目标列上限裁剪，并保留可检索的结构化错误字段；不能依赖数据库异常作为长度保护。

#### 工程扩展字段

- **check_ref**：`backend/app/application/processing/pipeline.py`（回归测试：`backend/tests/unit/test_processing_pipeline.py::test_stage_failure_log_summary_respects_storage_limit`）
- **recurrence**：`1`
- **tags**：processing-pipeline,error-handling,log-length,failure-closure,worker
