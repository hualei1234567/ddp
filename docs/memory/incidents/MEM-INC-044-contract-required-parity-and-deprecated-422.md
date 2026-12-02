### MEM-INC-044 | 新端点两个隐性坑：契约 required 与 Pydantic 默认值不一致致 parity 失败；starlette 弃用常量致 500

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-12-01`
- **适用范围**：项目 `DDP` | 环节 `API 路由 / 契约` | 批次/资产 `backend/app/api/v1/episode_time_sync.py`、`packages/contracts` | 密级 `INTERNAL`
- **核心结论**：（1）响应模型里带默认值的字段（如 `applied: bool = False`）在导出契约里是非必填，若 OpenAPI 把它写成 required，`check_contract_parity.py --strict` 失败；宽松的 `additionalProperties: true` 同样会因 runtime_only 键失败——必须写精确 schema，且让 Pydantic 与契约的 required 一致，不要往 parity-baseline 加豁免。（2）路由里 `raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY)` 在新版 starlette 触发 DeprecationWarning，被测试配置升为错误后变成 500；且绕过统一错误体。领域输入错误应抛 `app.core.errors.ValidationFailedError`。
- **关键依据与细节**：
  - 实测（2026-12-01，PR #202）：首版 6 个测试 1 个失败（500）；parity 两轮失败后才收敛。
  - 依赖注入别写 `Annotated[ProjectScope, get_project_scope]`，必须 `Depends(get_project_scope)`，否则被当作 body 字段报 422。
  - CI 前端 E2E 曾因 apt 镜像连接失败（基础设施），重跑即过，不要误判为代码问题。
- **影响与后续动作**：新增纯计算端点时，同步写精确契约，本地先跑 parity，再提 PR。

#### 工程扩展字段

- **check_ref**：`backend/tests/api/test_episode_time_sync_api.py`
- **recurrence**：`1`
- **tags**：contract-parity,pydantic,starlette,validation-error,openapi
