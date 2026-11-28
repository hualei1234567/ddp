# Badcase→DataRequest 闭环真实数据 E2E（V61-013/014 收口）

- 日期：2026-11-28
- 分支：feat/v61-loop（基线 b2c9dff）
- 测试：`backend/tests/api/test_modelops_feedback_loop_e2e.py::test_badcase_to_requirement_full_loop_e2e`
- 方式：真实 API（TestClient）+ 真实 SQLite + 真实身份仓储；不直调仓储层，不改业务代码。

## 闭环步骤图（文字）

```
冻结数据集版本 (build_frozen_version)
   └─ POST /models → 201
   └─ POST /models/{id}/versions + validate/publish → ready 版本 (201/200)
   └─ POST /evaluations (thresholds: success_rate≥0.9) → 202 QUEUED
   └─ callback evaluation.completed (success_rate=0.42) → 204
        → 评测 SUCCEEDED / verdict=FAIL   ←── 失败判定触发
   └─ POST /model-feedback (Badcase: SCENE_COVERAGE/MAJOR) → 201
   └─ POST /model-feedback/{id}/actions/create-requirement → 200 (REQUIREMENT_CREATED)
        → GET /data-requirements/{id}：
            source_feedback_ids=[feedback_id]      ← 归因链自动填充
            source_evaluation_ids=[evaluation_id]
   └─ 状态机：
        submit (200, SUBMITTED)
        approve by editor → 403（提交人不得自批）
        approve by owner (200, APPROVED)
        plan (200, PLANNED)
        start (200, IN_PROGRESS)
   └─ 补测：POST /evaluations → callback (success_rate=0.95, PASS)
        satisfy (200, SATISFIED，linked_dataset_version_ids=[version_id])
        close（未 link-retest）→ 409   ← close 门禁生效
        link-retest (200, retest_evaluation_ids=[retest_id])
        close (200, CLOSED)
        GET 复核：CLOSED + retest_evaluation_ids + source_feedback_ids 均在
```

## 每步真实响应码

| 步骤 | 接口 | 码 | 关键断言 |
|---|---|---|---|
| 建项目身份 | conftest `api_db`/`seed_identity` | — | owner/editor/成员关系 |
| 建模型 | POST /models | 201 | model_id |
| ready 版本 | versions+validate/publish（`_ready_version`） | 201/200 | READY |
| 评测创建 | POST /evaluations | 202 | QUEUED |
| 评测回调 | POST callback evaluation.completed | 204 | SUCCEEDED + verdict=FAIL |
| Badcase 反馈 | POST /model-feedback | 201 | feedback_id |
| 转需求 | POST …/create-requirement | 200 | REQUIREMENT_CREATED |
| 归因验证 | GET /data-requirements/{id} | 200 | source_feedback_ids / source_evaluation_ids 自动填充 |
| submit | actions/submit | 200 | SUBMITTED |
| 自批拒绝 | actions/approve (editor) | 403 | 域校验 |
| approve | actions/approve (owner) | 200 | APPROVED |
| plan / start | actions/plan, actions/start | 200 | PLANNED → IN_PROGRESS |
| 补测评测 | POST /evaluations + callback | 202/204 | PASS (0.95) |
| satisfy | actions/satisfy | 200 | SATISFIED + linked 版本 |
| close 门禁（前） | actions/close | 409 | 未 link-retest 拒绝（requirements.py `_apply_transition`） |
| link-retest | actions/link-retest | 200 | retest_evaluation_ids=[retest_id] |
| close 门禁（后） | actions/close | 200 | CLOSED，GET 复核归因字段保留 |

## 发现的缺口

- **无 API 级缺口**：闭环全链（评测→反馈→需求→9 态状态机→link-retest→close 门禁）现有路由全部走通，未发现缺路由。
- 说明：门禁语义以 `app/application/modelops/requirements.py` 为准——`close` 仅要求 `retest_evaluation_ids` 非空（不要求评测 PASS），与 `SATISFIED` 状态前置共同构成两道门；本测试按实际语义断言（未 link 时 409、link 后 200）。

## 与 V61-013/014 的对照结论

- V61-013（Badcase→需求归因）：`source_feedback_ids` / `source_evaluation_ids` 在 `create-requirement` 生产写入点（feedback.py:327）真实落库并经 API 读回，✅ 收口。
- V61-014（link-retest + close 门禁）：补测评测经 `link-retest` 关联、`retest_evaluation_ids` 读回非空、未 link 时 close 409 / link 后 close 200，✅ 收口。
- 本 E2E 补齐了 `test_modelops_api.py` 单点 API 覆盖之外的第一条全链闭环证据。

## 验证

```
ruff check tests            # All checks passed
ruff format --check tests   # 437 files already formatted
pytest tests/api/test_modelops_feedback_loop_e2e.py tests/api/test_modelops_api.py -q  # 24 passed
python3 scripts/check_secrets.py  # 通过
```
