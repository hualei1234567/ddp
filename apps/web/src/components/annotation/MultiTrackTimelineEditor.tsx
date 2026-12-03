import { CloseOutlined } from "@ant-design/icons";
import { Alert, Button, Form, Input, Modal, Select, Space, Tag, Tooltip, Typography, message } from "antd";
import type { PointerEvent as ReactPointerEvent } from "react";
import { useCallback, useMemo, useRef, useState } from "react";

import type { AtomicSkill, CompositeSkill } from "../../services/atomicSkills";
import { formatPlaybackClock } from "../../services/media";

export type TrackKey =
  | "L1"
  | "L2"
  | "L3"
  | "l2_success"
  | "l2_failure"
  | "l3_success"
  | "l3_failure";

export interface TrackSegmentItem {
  id: string;
  track: TrackKey;
  label: string;
  startSeconds: number;
  endSeconds: number;
  skillType?: "atomic" | "composite";
  skillId?: string;
  skillName?: string;
  note?: string;
}

export interface TrackLaneDef {
  key: TrackKey;
  label: string;
  accent: string;
  bgTint: string;
  badgeColor: string;
}

export const TRACK_LANE_DEFS: readonly TrackLaneDef[] = [
  { key: "L1", label: "L1 任务层", accent: "#d97706", bgTint: "rgba(245, 158, 11, 0.22)", badgeColor: "gold" },
  { key: "L2", label: "L2 组合技能层", accent: "#2563eb", bgTint: "rgba(37, 99, 235, 0.22)", badgeColor: "blue" },
  { key: "L3", label: "L3 原子技能层", accent: "#7c3aed", bgTint: "rgba(124, 58, 237, 0.22)", badgeColor: "purple" },
  { key: "l2_success", label: "L2 成功帧轨道", accent: "#16a34a", bgTint: "rgba(22, 163, 74, 0.25)", badgeColor: "success" },
  { key: "l2_failure", label: "L2 失败帧轨道", accent: "#dc2626", bgTint: "rgba(220, 38, 38, 0.25)", badgeColor: "error" },
  { key: "l3_success", label: "L3 成功帧轨道", accent: "#059669", bgTint: "rgba(5, 150, 105, 0.25)", badgeColor: "success" },
  { key: "l3_failure", label: "L3 失败帧轨道", accent: "#e11d48", bgTint: "rgba(225, 29, 72, 0.25)", badgeColor: "error" },
];

const NON_OVERLAP_GROUPS: Record<TrackKey, readonly TrackKey[]> = {
  L1: [],
  L2: ["L2"],
  L3: ["L3"],
  l2_success: ["l2_success", "l2_failure"],
  l2_failure: ["l2_success", "l2_failure"],
  l3_success: ["l3_success", "l3_failure"],
  l3_failure: ["l3_success", "l3_failure"],
};

export function validateTrackOverlap(
  track: TrackKey,
  startSeconds: number,
  endSeconds: number,
  existing: readonly TrackSegmentItem[],
  excludeId?: string,
): string | null {
  const conflictTracks = NON_OVERLAP_GROUPS[track];
  if (conflictTracks.length === 0) return null;
  for (const seg of existing) {
    if (excludeId && seg.id === excludeId) continue;
    if (!conflictTracks.includes(seg.track)) continue;
    if (startSeconds < seg.endSeconds - 0.001 && endSeconds > seg.startSeconds + 0.001) {
      const targetLane = TRACK_LANE_DEFS.find((d) => d.key === seg.track)?.label ?? seg.track;
      return `区间校验失败：与「${targetLane}」中的片段「${seg.label}」(${formatPlaybackClock(seg.startSeconds)}~${formatPlaybackClock(seg.endSeconds)}) 存在重叠（L2/L3 及成败帧轨道不允许重叠）`;
    }
  }
  return null;
}

interface PendingDraft {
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
  onDeleteSegment,
}: Props) {
  const [dragTrack, setDragTrack] = useState<TrackKey | null>(null);
  const [anchorRatio, setAnchorRatio] = useState<number | null>(null);
  const [cursorRatio, setCursorRatio] = useState<number | null>(null);
  const [overlapError, setOverlapError] = useState<string | null>(null);
  const [pendingDraft, setPendingDraft] = useState<PendingDraft | null>(null);
  const [form] = Form.useForm();
  const trackRefs = useRef<Partial<Record<TrackKey, HTMLDivElement | null>>>({});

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

  const handleTrackPointerDown = (track: TrackKey, e: ReactPointerEvent<HTMLDivElement>) => {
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

  const handleTrackPointerMove = (track: TrackKey, e: ReactPointerEvent<HTMLDivElement>) => {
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
    const startSec = Number((r1 * durationSeconds).toFixed(2));
    const endSec = Number((r2 * durationSeconds).toFixed(2));

    setDragTrack(null);
    setAnchorRatio(null);
    setCursorRatio(null);

    // 单击仅定位播放头，拖拽超过 0.12s 才弹出区间标注框
    if (endSec - startSec < 0.12) return;

    const err = validateTrackOverlap(track, startSec, endSec, segments);
    if (err) {
      setOverlapError(err);
      message.error(err);
      return;
    }

    setOverlapError(null);
    setPendingDraft({ track, startSeconds: startSec, endSeconds: endSec });
    form.resetFields();
    form.setFieldsValue({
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

  const handleConfirmDraft = async () => {
    if (!pendingDraft) return;
    try {
      const values = await form.validateFields();
      const err = validateTrackOverlap(
        pendingDraft.track,
        pendingDraft.startSeconds,
        pendingDraft.endSeconds,
        segments,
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
        skillName = compositeSkills.find((c) => c.composite_skill_id === skillId)?.name;
      }
      const finalLabel = (values.label as string | undefined)?.trim() || skillName || "未命名动作";
      onAddSegment({
        id: `seg-${pendingDraft.track}-${Date.now()}`,
        track: pendingDraft.track,
        label: finalLabel,
        startSeconds: pendingDraft.startSeconds,
        endSeconds: pendingDraft.endSeconds,
        skillType: skillId ? skillType : undefined,
        skillId,
        skillName,
        note: (values.note as string | undefined)?.trim() || undefined,
      });
      setPendingDraft(null);
      message.success(`已在轨道标注「${finalLabel}」`);
    } catch {
      // 表单校验未通过
    }
  };

  const playheadPct =
    durationSeconds > 0 ? Math.min(Math.max(playheadSeconds / durationSeconds, 0), 1) * 100 : 0;

  // 顶部时间刻度（6 等分）
  const ticks = useMemo(() => {
    const count = 6;
    return Array.from({ length: count + 1 }, (_, i) => {
      const sec = (durationSeconds * i) / count;
      return { pct: (i / count) * 100, label: formatPlaybackClock(sec), frame: Math.round(sec * fps) };
    });
  }, [durationSeconds, fps]);

  const draftLaneLabel =
    TRACK_LANE_DEFS.find((d) => d.key === pendingDraft?.track)?.label ?? pendingDraft?.track ?? "";

  const watchedSkillType = Form.useWatch("skillType", form) as "atomic" | "composite" | undefined;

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
        <div style={{ width: 132, flexShrink: 0, fontSize: 11, color: "#64748b", paddingLeft: 4 }}>
          轨道 / 时间刻度
        </div>
        <div style={{ flex: 1, position: "relative", height: 20, borderBottom: "1px solid #cbd5e1" }}>
          {ticks.map((t) => (
            <div
              key={t.pct}
              style={{
                position: "absolute",
                left: `${t.pct}%`,
                transform: t.pct === 100 ? "translateX(-100%)" : t.pct === 0 ? "none" : "translateX(-50%)",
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
          const isDraggingThis = dragTrack === lane.key && anchorRatio !== null && cursorRatio !== null;
          const previewLeft = isDraggingThis ? Math.min(anchorRatio, cursorRatio) * 100 : 0;
          const previewWidth = isDraggingThis ? Math.abs(cursorRatio - anchorRatio) * 100 : 0;

          return (
            <div
              key={lane.key}
              data-testid={`timeline-lane-${lane.key}`}
              style={{ display: "flex", alignItems: "center", gap: 8 }}
            >
              <div style={{ width: 124, flexShrink: 0 }}>
                <Tag color={lane.badgeColor} style={{ margin: 0, width: "100%", textAlign: "center" }}>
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
                  border: isDraggingThis ? `1px dashed ${lane.accent}` : "1px solid #e2e8f0",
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
                    ((seg.endSeconds - seg.startSeconds) / durationSeconds) * 100,
                    2.5,
                  );
                  const f1 = Math.round(seg.startSeconds * fps);
                  const f2 = Math.round(seg.endSeconds * fps);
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
                        <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>
                          {seg.label}
                          {seg.skillName && seg.skillName !== seg.label ? ` (${seg.skillName})` : ""}
                        </span>
                        <Button
                          type="text"
                          size="small"
                          icon={<CloseOutlined style={{ fontSize: 10 }} />}
                          onClick={(e) => {
                            e.stopPropagation();
                            onDeleteSegment(seg.id);
                          }}
                          style={{ width: 16, height: 16, minWidth: 16, padding: 0 }}
                        />
                      </div>
                    </Tooltip>
                  );
                })}

                {/* 贯穿全轨道的同步红色播放头 */}
                <div
                  style={{
                    position: "absolute",
                    top: 0,
                    bottom: 0,
                    left: `${playheadPct}%`,
                    width: 2,
                    background: "#ef4444",
                    pointerEvents: "none",
                    zIndex: 4,
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>

      <Typography.Text type="secondary" style={{ display: "block", marginTop: 6, fontSize: 12 }}>
        操作提示：在任意一条轨道上按住鼠标左键拖拽即可框选帧区间并命名/绑定原子或组合技能（拖动时上方画面实时跟随）；L2、L3 及对应成功/失败帧轨道自动强制防重叠校验。
      </Typography.Text>

      {/* 鼠标拖选区间后的命名与技能绑定弹窗 */}
      <Modal
        open={pendingDraft !== null}
        title={`标注区间 · ${draftLaneLabel}`}
        okText="确认写入轨道"
        cancelText="取消"
        onCancel={() => setPendingDraft(null)}
        onOk={() => void handleConfirmDraft()}
      >
        {pendingDraft && (
          <Space direction="vertical" style={{ width: "100%", marginBottom: 12 }}>
            <Tag color="geekblue">
              帧区间：F{Math.round(pendingDraft.startSeconds * fps)} ~ F
              {Math.round(pendingDraft.endSeconds * fps)}（
              {formatPlaybackClock(pendingDraft.startSeconds)} ~{" "}
              {formatPlaybackClock(pendingDraft.endSeconds)}）
            </Tag>
          </Space>
        )}
        <Form form={form} layout="vertical">
          <Form.Item
            name="label"
            label="动作名称"
            rules={[{ required: true, message: "请输入动作名称或选择下方技能" }]}
          >
            <Input placeholder="例：抓取咖啡壶手柄 / 双臂拧开瓶盖" />
          </Form.Item>
          <Form.Item name="skillType" label="关联技能类型">
            <Select
              options={[
                { value: "atomic", label: `原子技能 (${atomicSkills.length} 条)` },
                { value: "composite", label: `组合技能 (${compositeSkills.length} 套)` },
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
                    ? compositeSkills.find((c) => c.composite_skill_id === val)?.name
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
