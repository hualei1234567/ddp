### MEM-INC-046 | 时间轴秒级取整与帧显示语义造成 60/60 假重叠

- **类型与状态**：`INC` | 状态：`ACTIVE`
- **版本与血缘**：当前版本 `v1.0` | 替代旧版 `无` | 生效时间 `2026-12-03`
- **适用范围**：项目 `DDP` | 环节 `多视角标注时间轴` | 批次/资产 `无` | 密级 `内部`
- **核心结论（1-3句话说清是什么、定什么）**：多轨片段必须以整数帧区间作为权威边界，禁止先转秒再用浮点容差判断重叠。当前 UI 采用闭区间展示语义，连续片段必须是 `F48~F60` 与 `F61~F70`；共享 `F60` 必须拒绝。服务端提交目前已对声明的纳秒 `time_range` 强制要求 Episode bounds，并保持左闭右开 `[start_ns,end_ns)`；但因 AnnotationRecord 尚无 `stream_id/start_frame/end_frame`，同轨帧重叠的服务端权威校验仍未实现。
- **关键依据与细节（数据、实验、试采或排障事实）**：旧实现以 `startSeconds/endSeconds` 和 `0.001` 秒容差校验，拖拽/编辑/快捷打点分别取整，导致边界显示与实际判断不一致；修复后新增 `startFrame/endFrame` 兼容旧草稿，所有新增/编辑/切分/成功失败打点统一按整数帧校验，`F48~F60` 后续 `F61~F70` 通过，`F60~F70` 被拒绝。前端测试 `multiTrackTimeline.test.ts` 覆盖相邻、共享边界和旧草稿迁移。
- **影响与后续动作（对工期、成本、质量、SOP、脚本的影响及责任人/截止时间）**：继续将前端帧校验视为即时反馈；服务端已对已有纳秒时间片段执行 fail-closed Episode bounds 校验，不能让 localStorage 草稿绕过服务端。若要实现同轨帧重叠权威校验，必须先经 ADR/契约评审增加明确的流与帧定位字段，再补迁移、API 和跨流/末帧测试。

#### 工程扩展字段

- **check_ref**：`apps/web/src/services/multiTrackTimeline.test.ts`
- **recurrence**：`1`
- **tags**：annotation,timeline,frame-boundary,overlap,multiview,frontend
