import { CloseOutlined, EditOutlined } from "@ant-design/icons";
import {
  Alert,
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Tag,
  Tooltip,
  Typography,
  message,
} from "antd";
import type { PointerEvent as ReactPointerEvent } from "react";
import { useCallback, useMemo, useRef, useState } from "react";

import type { AtomicSkill, CompositeSkill } from "../../services/atomicSkills";
import { formatPlaybackClock } from "../../services/media";
import {
  getTrackFrameRange,
  TRACK_LANE_DEFS,
  validateTrackOverlap,
  type TrackKey,
  type TrackSegmentItem,
} from "../../services/multiTrackTimeline";

interface PendingDraft {
  editingId?: string;
  track: TrackKey;
  startSeconds: number;
  endSeconds: number;
}

interface Props {
  durationSeconds: number;
  fps: number;
  playheadSeconds: number;
  visibleTracks: readonly TrackKey[];
  segments: readonly TrackSegmentItem[];
  atomicSkills: readonly AtomicSkill[];
  compositeSkills: readonly CompositeSkill[];
  onSeek: (seconds: number) => void;
  onAddSegment: (item: TrackSegmentItem) => void;
  onUpdateSegment: (item: TrackSegmentItem) => void;
  onDeleteSegment: (id: string) => void;
}

export default function MultiTrackTimelineEditor({
  durationSeconds,
  fps,
  playheadSeconds,
  visibleTracks,
  segments,
  atomicSkills,
  compositeSkills,
  onSeek,
  onAddSegment,
  onUpdateSegment,
  onDeleteSegment,
}: Props) {
  const [dragTrack, setDragTrack] = useState<TrackKey | null>(null);
  const [draggingPlayhead, setDraggingPlayhead] = useState(false);
  const [anchorRatio, setAnchorRatio] = useState<number | null>(null);
  const [cursorRatio, setCursorRatio] = useState<number | null>(null);
  const [overlapError, setOverlapError] = useState<string | null>(null);
  const [pendingDraft, setPendingDraft] = useState<PendingDraft | null>(null);
  const [form] = Form.useForm();
  const trackRefs = useRef<Partial<Record<TrackKey, HTMLDivElement | null>>>(
    {},
  );

  const visibleLanes = useMemo(() => {
    const set = new Set(visibleTracks);
    return TRACK_LANE_DEFS.filter((d) => set.has(d.key));
  }, [visibleTracks]);

  const ratioFromPointer = useCallback(
    (track: TrackKey, clientX: number): number | null => {
      const el = trackRefs.current[track];
      if (!el) return null;
      const rect = el.getBoundingClientRect();
      if (rect.width <= 0) return null;
      return Math.min(Math.max((clientX - rect.left) / rect.width, 0), 1);
    },
    [],
  );

  const handlePlayheadPointerDown = (
    track: TrackKey,
    e: ReactPointerEvent<HTMLDivElement>,
  ) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    const ratio = ratioFromPointer(track, e.clientX);
    if (ratio === null) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setDraggingPlayhead(true);
    onSeek(Number((ratio * durationSeconds).toFixed(3)));
  };

  const handlePlayheadPointerMove = (
    track: TrackKey,
    e: ReactPointerEvent<HTMLDivElement>,
  ) => {
    if (!draggingPlayhead) return;
    e.stopPropagation();
    const ratio = ratioFromPointer(track, e.clientX);
    if (ratio === null) return;
    onSeek(Number((ratio * durationSeconds).toFixed(3)));
  };

  const handlePlayheadPointerUp = (e: ReactPointerEvent<HTMLDivElement>) => {
    e.stopPropagation();
    setDraggingPlayhead(false);
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
  };

  const handleTrackPointerDown = (
    track: TrackKey,
    e: ReactPointerEvent<HTMLDivElement>,
  ) => {
    if (e.button !== 0) return;
    const ratio = ratioFromPointer(track, e.clientX);
    if (ratio === null) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragTrack(track);
    setAnchorRatio(ratio);
    setCursorRatio(ratio);
    setOverlapError(null);
    onSeek(Number((ratio * durationSeconds).toFixed(3)));
  };

  const handleTrackPointerMove = (
    track: TrackKey,
    e: ReactPointerEvent<HTMLDivElement>,
  ) => {
    if (dragTrack !== track || anchorRatio === null) return;
    const ratio = ratioFromPointer(track, e.clientX);
    if (ratio === null) return;
    setCursorRatio(ratio);
    onSeek(Number((ratio * durationSeconds).toFixed(3)));
  };

  const handleTrackPointerUp = (track: TrackKey) => {
    if (dragTrack !== track || anchorRatio === null || cursorRatio === null) {
      setDragTrack(null);
      setAnchorRatio(null);
      setCursorRatio(null);
      return;
    }
    const r1 = Math.min(anchorRatio, cursorRatio);
    const r2 = Math.max(anchorRatio, cursorRatio);
    const startSec = Number((r1 * durationSeconds).toFixed(4));
    const endSec = Number((r2 * durationSeconds).toFixed(4));
    const startFrame = Math.round(startSec * fps);
    const endFrame = Math.round(endSec * fps);

    setDragTrack(null);
    setAnchorRatio(null);
    setCursorRatio(null);

    // 单击仅定位播放头，拖拽超过 0.12s 才弹出区间标注框
    if (endFrame <= startFrame) return;

    const err = validateTrackOverlap(
      track,
      startFrame,
      endFrame,
      segments,
      undefined,
      fps,
    );
    if (err) {
      setOverlapError(err);
      message.error(err);
      return;
    }

    setOverlapError(null);
    setPendingDraft({ track, startSeconds: startSec, endSeconds: endSec });
    form.resetFields();
    form.setFieldsValue({
      startFrame,
      endFrame,
      skillType: track === "L2" ? "composite" : "atomic",
      label:
        track === "l2_success"
          ? "L2 成功区间"
          : track === "l2_failure"
            ? "L2 失败区间"
            : track === "l3_success"
              ? "L3 成功区间"
              : track === "l3_failure"
                ? "L3 失败区间"
                : "",
    });
  };

  const openEditSegment = (seg: TrackSegmentItem) => {
    const frameRange = getTrackFrameRange(seg, fps);
    setOverlapError(null);
    setPendingDraft({
      editingId: seg.id,
      track: seg.track,
      startSeconds: frameRange.startFrame / fps,
      endSeconds: frameRange.endFrame / fps,
    });
    form.resetFields();
    form.setFieldsValue({
      startFrame: frameRange.startFrame,
      endFrame: frameRange.endFrame,
      label: seg.label,
      skillType: seg.skillType ?? (seg.track === "L2" ? "composite" : "atomic"),
      skillId: seg.skillId,
      note: seg.note,
    });
  };

  const handleConfirmDraft = async () => {
    if (!pendingDraft) return;
    try {
      const values = await form.validateFields();
      const totalF = Math.max(1, Math.round(durationSeconds * fps));
      const sf = Math.max(0, Math.min(totalF, Number(values.startFrame ?? 0)));
      const ef = Math.max(
        0,
        Math.min(totalF, Number(values.endFrame ?? totalF)),
      );
      if (ef <= sf) {
        message.error("结束帧必须大于起始帧");
        return;
      }
      const startSec = Number((sf / fps).toFixed(4));
      const endSec = Number((ef / fps).toFixed(4));
      const err = validateTrackOverlap(
        pendingDraft.track,
        sf,
        ef,
        segments,
        pendingDraft.editingId,
        fps,
      );
      if (err) {
        message.error(err);
        return;
      }
      const skillType = values.skillType as "atomic" | "composite" | undefined;
      const skillId = values.skillId as string | undefined;
      let skillName: string | undefined;
      if (skillId && skillType === "atomic") {
        skillName = atomicSkills.find((s) => s.skill_id === skillId)?.name;
      } else if (skillId && skillType === "composite") {
        skillName = compositeSkills.find(
          (c) => c.composite_skill_id === skillId,
        )?.name;
      }
      const finalLabel =
        (values.label as string | undefined)?.trim() ||
        skillName ||
        "未命名动作";
      const nextItem: TrackSegmentItem = {
        id: pendingDraft.editingId ?? `seg-${pendingDraft.track}-${Date.now()}`,
        track: pendingDraft.track,
        label: finalLabel,
        startSeconds: startSec,
        endSeconds: endSec,
        startFrame: sf,
        endFrame: ef,
        skillType: skillId ? skillType : undefined,
        skillId,
        skillName,
        note: (values.note as string | undefined)?.trim() || undefined,
      };
      if (pendingDraft.editingId) {
        onUpdateSegment(nextItem);
        message.success(`已更新轨道片段「${finalLabel}」(F${sf}~F${ef})`);
      } else {
        onAddSegment(nextItem);
        message.success(`已在轨道标注「${finalLabel}」(F${sf}~F${ef})`);
      }
      setPendingDraft(null);
    } catch {
      // 表单校验未通过
    }
  };

  const playheadPct =
    durationSeconds > 0
      ? Math.min(Math.max(playheadSeconds / durationSeconds, 0), 1) * 100
      : 0;

  // 顶部时间刻度（6 等分）
  const ticks = useMemo(() => {
    const count = 6;
    return Array.from({ length: count + 1 }, (_, i) => {
      const sec = (durationSeconds * i) / count;
      return {
        pct: (i / count) * 100,
        label: formatPlaybackClock(sec),
        frame: Math.round(sec * fps),
      };
    });
  }, [durationSeconds, fps]);

  const draftLaneLabel =
    TRACK_LANE_DEFS.find((d) => d.key === pendingDraft?.track)?.label ??
    pendingDraft?.track ??
    "";

  const watchedSkillType = Form.useWatch("skillType", form) as
    | "atomic"
    | "composite"
    | undefined;

  return (
    <div style={{ width: "100%" }}>
      {overlapError && (
        <Alert
          type="error"
          showIcon
          closable
          onClose={() => setOverlapError(null)}
          message={overlapError}
          style={{ marginBottom: 8 }}
        />
      )}

      {/* 刻度尺头 */}
      <div style={{ display: "flex", alignItems: "center", marginBottom: 4 }}>
        <div
          style={{
            width: 132,
            flexShrink: 0,
            fontSize: 11,
            color: "#64748b",
            paddingLeft: 4,
          }}
        >
          轨道 / 时间刻度
        </div>
        <div
          style={{
            flex: 1,
            position: "relative",
            height: 20,
            borderBottom: "1px solid #cbd5e1",
          }}
        >
          {ticks.map((t) => (
            <div
              key={t.pct}
              style={{
                position: "absolute",
                left: `${t.pct}%`,
                transform:
                  t.pct === 100
                    ? "translateX(-100%)"
                    : t.pct === 0
                      ? "none"
                      : "translateX(-50%)",
                fontSize: 10,
                color: "#64748b",
                whiteSpace: "nowrap",
                fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
              }}
            >
              {t.label} (F{t.frame})
            </div>
          ))}
        </div>
      </div>

      {/* 独立可视化轨道列表 */}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 6,
          border: "1px solid #e2e8f0",
          borderRadius: 8,
          padding: 8,
          background: "#ffffff",
        }}
      >
        {visibleLanes.map((lane) => {
          const laneSegments = segments.filter((s) => s.track === lane.key);
          const isDraggingThis =
            dragTrack === lane.key &&
            anchorRatio !== null &&
            cursorRatio !== null;
          const previewLeft = isDraggingThis
            ? Math.min(anchorRatio, cursorRatio) * 100
            : 0;
          const previewWidth = isDraggingThis
            ? Math.abs(cursorRatio - anchorRatio) * 100
            : 0;

          return (
            <div
              key={lane.key}
              data-testid={`timeline-lane-${lane.key}`}
              style={{ display: "flex", alignItems: "center", gap: 8 }}
            >
              <div style={{ width: 124, flexShrink: 0 }}>
                <Tag
                  color={lane.badgeColor}
                  style={{ margin: 0, width: "100%", textAlign: "center" }}
                >
                  {lane.label}
                </Tag>
              </div>
              <div
                ref={(el) => {
                  trackRefs.current[lane.key] = el;
                }}
                onPointerDown={(e) => handleTrackPointerDown(lane.key, e)}
                onPointerMove={(e) => handleTrackPointerMove(lane.key, e)}
                onPointerUp={() => handleTrackPointerUp(lane.key)}
                style={{
                  flex: 1,
                  position: "relative",
                  height: 36,
                  borderRadius: 6,
                  background: "#f1f5f9",
                  border: isDraggingThis
                    ? `1px dashed ${lane.accent}`
                    : "1px solid #e2e8f0",
                  cursor: "crosshair",
                  userSelect: "none",
                  overflow: "hidden",
                }}
              >
                {/* 拖拽中的实时选区高亮 */}
                {isDraggingThis && previewWidth > 0.2 && (
                  <div
                    style={{
                      position: "absolute",
                      top: 2,
                      bottom: 2,
                      left: `${previewLeft}%`,
                      width: `${previewWidth}%`,
                      background: lane.bgTint,
                      border: `1.5px dashed ${lane.accent}`,
                      borderRadius: 4,
                      pointerEvents: "none",
                      zIndex: 2,
                    }}
                  />
                )}

                {/* 已有片段渲染 */}
                {laneSegments.map((seg) => {
                  const leftPct = (seg.startSeconds / durationSeconds) * 100;
                  const widthPct = Math.max(
                    ((seg.endSeconds - seg.startSeconds) / durationSeconds) *
                      100,
                    2.5,
                  );
                  const frameRange = getTrackFrameRange(seg, fps);
                  const f1 = frameRange.startFrame;
                  const f2 = frameRange.endFrame;
                  return (
                    <Tooltip
                      key={seg.id}
                      title={`${seg.label}${seg.skillName ? ` · 关联技能: ${seg.skillName}` : ""} | F${f1}~F${f2} (${formatPlaybackClock(seg.startSeconds)}~${formatPlaybackClock(seg.endSeconds)})${seg.note ? ` · ${seg.note}` : ""}`}
                    >
                      <div
                        onPointerDown={(e) => e.stopPropagation()}
                        onClick={(e) => {
                          e.stopPropagation();
                          onSeek(seg.startSeconds);
                        }}
                        style={{
                          position: "absolute",
                          top: 3,
                          bottom: 3,
                          left: `${leftPct}%`,
                          width: `${widthPct}%`,
                          background: lane.bgTint,
                          border: `1.5px solid ${lane.accent}`,
                          borderRadius: 4,
                          padding: "0 6px",
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: 4,
                          fontSize: 11,
                          fontWeight: 500,
                          color: "#0f172a",
                          cursor: "pointer",
                          overflow: "hidden",
                          whiteSpace: "nowrap",
                          zIndex: 3,
                        }}
                      >
                        <span
                          style={{
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                          }}
                        >
                          {seg.label} [F{f1}~F{f2}]
                          {seg.skillName && seg.skillName !== seg.label
                            ? ` · ${seg.skillName}`
                            : ""}
                        </span>
                        <Space size={2} style={{ flexShrink: 0 }}>
                          <Button
                            type="text"
                            size="small"
                            title="编辑名称/帧区间"
                            icon={<EditOutlined style={{ fontSize: 10 }} />}
                            onClick={(e) => {
                              e.stopPropagation();
                              openEditSegment(seg);
                            }}
                            style={{
                              width: 16,
                              height: 16,
                              minWidth: 16,
                              padding: 0,
                            }}
                          />
                          <Button
                            type="text"
                            size="small"
                            title="删除该片段"
                            icon={<CloseOutlined style={{ fontSize: 10 }} />}
                            onClick={(e) => {
                              e.stopPropagation();
                              onDeleteSegment(seg.id);
                            }}
                            style={{
                              width: 16,
                              height: 16,
                              minWidth: 16,
                              padding: 0,
                            }}
                          />
                        </Space>
                      </div>
                    </Tooltip>
                  );
                })}

                {/* 独立播放头：拖动只定位播放位置，不创建区间。 */}
                <div
                  role="slider"
                  aria-label="轨道播放头"
                  aria-valuemin={0}
                  aria-valuemax={Math.round(durationSeconds * fps)}
                  aria-valuenow={Math.round(playheadSeconds * fps)}
                  onPointerDown={(e) => handlePlayheadPointerDown(lane.key, e)}
                  onPointerMove={(e) => handlePlayheadPointerMove(lane.key, e)}
                  onPointerUp={handlePlayheadPointerUp}
                  onPointerCancel={handlePlayheadPointerUp}
                  style={{
                    position: "absolute",
                    top: -2,
                    bottom: -2,
                    left: `${playheadPct}%`,
                    width: 12,
                    transform: "translateX(-6px)",
                    cursor: draggingPlayhead ? "grabbing" : "ew-resize",
                    zIndex: 5,
                    touchAction: "none",
                  }}
                >
                  <div
                    style={{
                      position: "absolute",
                      top: 0,
                      bottom: 0,
                      left: 5,
                      width: 2,
                      background: "#ef4444",
                      boxShadow: "0 0 0 1px rgba(255,255,255,0.65)",
                      pointerEvents: "none",
                    }}
                  />
                </div>
              </div>
            </div>
          );
        })}
      </div>

      <Typography.Text
        type="secondary"
        style={{ display: "block", marginTop: 6, fontSize: 12 }}
      >
        操作提示：在任意一条轨道上按住鼠标左键拖拽即可框选帧区间并命名/绑定原子或组合技能（拖动时上方画面实时跟随）；L2、L3
        及对应成功/失败帧轨道自动强制防重叠校验。
      </Typography.Text>

      {/* 鼠标拖选/编辑区间弹窗（支持命名、微调起止帧、关联原子/组合技能） */}
      <Modal
        open={pendingDraft !== null}
        title={`${pendingDraft?.editingId ? "编辑区间标注" : "新建区间标注"} · ${draftLaneLabel}`}
        okText={pendingDraft?.editingId ? "保存更改" : "确认写入轨道"}
        cancelText="取消"
        onCancel={() => setPendingDraft(null)}
        onOk={() => void handleConfirmDraft()}
      >
        <Form form={form} layout="vertical">
          <Space style={{ display: "flex", marginBottom: 4 }} size={12}>
            <Form.Item
              name="startFrame"
              label={`起始帧 (0~${Math.round(durationSeconds * fps)})`}
              rules={[{ required: true, message: "请输入起始帧" }]}
              style={{ flex: 1 }}
            >
              <InputNumber
                min={0}
                max={Math.round(durationSeconds * fps)}
                style={{ width: "100%" }}
              />
            </Form.Item>
            <Form.Item
              name="endFrame"
              label={`结束帧 (0~${Math.round(durationSeconds * fps)})`}
              rules={[{ required: true, message: "请输入结束帧" }]}
              style={{ flex: 1 }}
            >
              <InputNumber
                min={1}
                max={Math.round(durationSeconds * fps)}
                style={{ width: "100%" }}
              />
            </Form.Item>
          </Space>
          <Form.Item
            name="label"
            label="动作名称"
            rules={[
              { required: true, message: "请输入动作名称或选择下方技能" },
            ]}
          >
            <Input placeholder="例：抓取咖啡壶手柄 / 双臂拧开瓶盖" />
          </Form.Item>
          <Form.Item name="skillType" label="关联技能类型">
            <Select
              options={[
                {
                  value: "atomic",
                  label: `原子技能 (${atomicSkills.length} 条)`,
                },
                {
                  value: "composite",
                  label: `组合技能 (${compositeSkills.length} 套)`,
                },
              ]}
            />
          </Form.Item>
          <Form.Item name="skillId" label="绑定原子技能或组合技能（可选）">
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder="搜索并选择原子技能或组合技能"
              onChange={(val) => {
                if (!val) return;
                const found =
                  watchedSkillType === "composite"
                    ? compositeSkills.find((c) => c.composite_skill_id === val)
                        ?.name
                    : atomicSkills.find((s) => s.skill_id === val)?.name;
                if (found && !form.getFieldValue("label")) {
                  form.setFieldValue("label", found);
                }
              }}
              options={
                watchedSkillType === "composite"
                  ? compositeSkills.map((c) => ({
                      value: c.composite_skill_id,
                      label: `[${c.category}] ${c.name} (${c.step_count} 步)`,
                    }))
                  : atomicSkills.map((s) => ({
                      value: s.skill_id,
                      label: `${s.name} (${s.action_id}) · ${s.fps_interval.label}`,
                    }))
              }
            />
          </Form.Item>
          <Form.Item name="note" label="备注 / 失败原因（可选）">
            <Input placeholder="补充衔接说明或失败归因" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
