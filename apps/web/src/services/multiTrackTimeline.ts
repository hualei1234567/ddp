import { formatPlaybackClock } from "./media";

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
  { key: "L2", label: "L2 动作内容层", accent: "#2563eb", bgTint: "rgba(37, 99, 235, 0.22)", badgeColor: "blue" },
  { key: "L3", label: "L3 动作细则层", accent: "#7c3aed", bgTint: "rgba(124, 58, 237, 0.22)", badgeColor: "purple" },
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
  // 1. 层级包含校验：L3 动作细则必须落在已标注的 L2 动作内容区间内
  if (track === "L3") {
    const l2Segments = existing.filter((s) => s.track === "L2");
    const parentL2 = l2Segments.find(
      (s) => startSeconds >= s.startSeconds - 0.05 && endSeconds <= s.endSeconds + 0.05,
    );
    if (!parentL2) {
      return "层级校验失败：L3 动作细则必须落在已标注的 L2 动作内容区间内，请先在「L2 动作内容层」框选对应动作段";
    }
  }

  // 2. 防重叠校验：L2/L3 同层及 L2/L3 成败帧轨道禁止重叠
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
