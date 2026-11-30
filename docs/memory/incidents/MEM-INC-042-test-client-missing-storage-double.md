### MEM-INC-042 | 测试没注入对象存储替身，用例打到真实 S3 后报「存储不可用」

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-11-30`
- **适用范围**：项目 `DDP` | 环节 `API 集成测试 / 依赖注入` | 批次/资产 `V61-023 上传许可门禁` | 密级 `INTERNAL`
- **核心结论**：`make_client(factory, user_id)` **默认不注入** `object_storage`，创建上传会话会真的去连 S3。CI 里没有对象存储，用例全部 `503 object_storage_unavailable`——测试想校验「许可门禁是否放行」，失败却发生在门禁之前，报错信息完全指错了方向。
- **关键依据与细节**：
  - 现象：`test_upload_license_gate.py` 6 条用例全红，错误码 `object_storage_unavailable`；本地有 MinIO 时反而通过，问题只在 CI 暴露。
  - 根因：`make_client` 的 `object_storage` 参数默认 `None`，此时不覆盖 `get_object_storage`，走真实 `S3MultipartStorage`。
  - 修复：fixture 里 `make_client(..., object_storage=FakeMultipartStorage())`。
  - 为什么本地没挡住：本机 `docker compose up` 起了 MinIO，真实 S3 调用成功；**「本地绿」不等于「CI 绿」**，凡是构造 `TestClient` 的用例都要问一句「它会不会真的出网」。
- **影响与后续动作**：凡是走 `make_client` 且路径会触达对象存储的用例，必须显式注入 `FakeMultipartStorage`。新增 API 集成测试时，先确认被测路径的下游依赖是否都在 `dependency_overrides` 里。

#### 工程扩展字段

- **check_ref**：`backend/tests/api/test_upload_license_gate.py::test_gated_source_requires_acknowledgement`
- **recurrence**：`1`
- **tags**：testing,dependency-injection,object-storage,ci-only-failure,false-negative
