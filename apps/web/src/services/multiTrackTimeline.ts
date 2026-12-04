import type {
  DraftFieldValue,
  EpisodeFormValues,
  FieldIssue,
} from "./annotationValidation";
import { relativeSecondsToNs } from "./media";
import type {
  AnnotationLevel,
  AnnotationSchema,
  LabelDefinition,
} from "../types/annotation";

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
  /** Inclusive frame range; optional only for migration of old local drafts. */
  startFrame?: number;
  endFrame?: number;
  skillType?: "atomic" | "composite";
  skillId?: string;
  skillName?: string;
  note?: string;
}

export interface TrackFrameRange {
  startFrame: number;
  endFrame: number;
}

const TRACK_KEYS = new Set<TrackKey>([
  "L1",
  "L2",
  "L3",
  "l2_success",
  "l2_failure",
  "l3_success",
  "l3_failure",
]);

function isTrackKey(value: unknown): value is TrackKey {
  return typeof value === "string" && TRACK_KEYS.has(value as TrackKey);
}

function isOptionalNonNegativeInteger(
  value: unknown,
): value is number | undefined {
  return (
    value === undefined ||
    (typeof value === "number" && Number.isInteger(value) && value >= 0)
  );
}

/** 严格解析一次性迁移的旧 localStorage 数据，非法数据不进入工作台。 */
export function parseTrackSegments(value: unknown): TrackSegmentItem[] | null {
  if (!Array.isArray(value)) return null;
  const parsed: TrackSegmentItem[] = [];
  for (const item of value) {
    if (typeof item !== "object" || item === null || Array.isArray(item)) {
      return null;
    }
    const segment = item as Record<string, unknown>;
    if (
      typeof segment.id !== "string" ||
      !isTrackKey(segment.track) ||
      typeof segment.label !== "string" ||
      typeof segment.startSeconds !== "number" ||
      !Number.isFinite(segment.startSeconds) ||
      typeof segment.endSeconds !== "number" ||
      !Number.isFinite(segment.endSeconds) ||
      segment.startSeconds < 0 ||
      segment.endSeconds <= segment.startSeconds ||
      !isOptionalNonNegativeInteger(segment.startFrame) ||
      !isOptionalNonNegativeInteger(segment.endFrame) ||
      (segment.skillType !== undefined &&
        segment.skillType !== "atomic" &&
        segment.skillType !== "composite") ||
      (segment.skillId !== undefined && typeof segment.skillId !== "string") ||
      (segment.skillName !== undefined &&
        typeof segment.skillName !== "string") ||
      (segment.note !== undefined && typeof segment.note !== "string")
    ) {
      return null;
    }
    parsed.push({
      id: segment.id,
      track: segment.track,
      label: segment.label,
      startSeconds: segment.startSeconds,
      endSeconds: segment.endSeconds,
      startFrame: segment.startFrame as number | undefined,
      endFrame: segment.endFrame as number | undefined,
      skillType: segment.skillType as TrackSegmentItem["skillType"],
      skillId: segment.skillId as string | undefined,
      skillName: segment.skillName as string | undefined,
      note: segment.note as string | undefined,
    });
  }
  return parsed;
}

export function getTrackFrameRange(
  segment: TrackSegmentItem,
  fps: number,
): TrackFrameRange {
  return {
    startFrame: Number.isInteger(segment.startFrame)
      ? Math.max(0, segment.startFrame as number)
      : Math.max(0, Math.round(segment.startSeconds * fps)),
    endFrame: Number.isInteger(segment.endFrame)
      ? Math.max(0, segment.endFrame as number)
      : Math.max(0, Math.round(segment.endSeconds * fps)),
  };
}

export type TimelineSegmentsByEpisode = Record<string, TrackSegmentItem[]>;

export interface TimelineEpisodeBounds {
  episode_id: string;
  start_time_ns: string;
}

export interface TimelineValueBuildResult {
  values: Record<string, EpisodeFormValues>;
  issues: FieldIssue[];
}

const TEMPORAL_LABEL_TYPES = new Set<LabelDefinition["label_type"]>([
  "TIME_RANGE",
  "ACTION_SEGMENT",
]);
const TEXT_LABEL_TYPES = new Set<LabelDefinition["label_type"]>([
  "STRING",
  "FREE_TEXT",
]);
const TRACK_LEVELS: Partial<Record<TrackKey, AnnotationLevel>> = {
  L1: "SEMANTIC_TASK",
  L2: "SEMANTIC_SUBTASK",
  L3: "SEMANTIC_EVENT",
};

function segmentLabelDefinitions(
  schema: AnnotationSchema,
  track: TrackKey,
): LabelDefinition[] {
  if (
    track === "l2_success" ||
    track === "l2_failure" ||
    track === "l3_success" ||
    track === "l3_failure"
  ) {
    return schema.labels.filter((label) => label.label_type === "OUTCOME_SPAN");
  }
  const level = TRACK_LEVELS[track];
  return level === undefined
    ? []
    : schema.labels.filter(
        (label) =>
          label.level === level && TEMPORAL_LABEL_TYPES.has(label.label_type),
      );
}

function segmentTextDefinitions(
  schema: AnnotationSchema,
  track: TrackKey,
): LabelDefinition[] {
  const level = TRACK_LEVELS[track];
  return level === undefined
    ? []
    : schema.labels.filter(
        (label) =>
          label.level === level && TEXT_LABEL_TYPES.has(label.label_type),
      );
}

function timelineIssue(episodeId: string, message: string): FieldIssue {
  return { field: `${episodeId}.__timeline__`, message };
}

function readStringArray(value: unknown): string[] | null {
  return Array.isArray(value) && value.every((item) => typeof item === "string")
    ? value
    : null;
}

function outcomeValue(
  segment: TrackSegmentItem,
  startNs: number,
  endNs: number,
): string {
  const isSuccess =
    segment.track === "l2_success" || segment.track === "l3_success";
  return JSON.stringify({
    start_time_ns: startNs,
    end_time_ns: endNs,
    outcome: isSuccess ? "SUCCESS" : "FAILURE",
    ...(isSuccess
      ? {}
      : {
          error_category: segment.note,
          ...(segment.note ? { error_detail: segment.note } : {}),
        }),
  });
}

/** 将多轨片段映射到已发布 Schema 的现有标签字段。 */
export function mergeTimelineSegmentsIntoValues(
  schema: AnnotationSchema,
  episodes: readonly TimelineEpisodeBounds[],
  valuesByEpisode: Record<string, EpisodeFormValues>,
  segmentsByEpisode: Readonly<Record<string, readonly TrackSegmentItem[]>>,
): TimelineValueBuildResult {
  const values: Record<string, EpisodeFormValues> = {};
  const issues: FieldIssue[] = [];
  for (const episode of episodes) {
    values[episode.episode_id] = {
      ...(valuesByEpisode[episode.episode_id] ?? {}),
    };
    const segments = segmentsByEpisode[episode.episode_id] ?? [];
    const assignedLabelKeys = new Map<string, TrackKey>();
    const byTrack = new Map<TrackKey, TrackSegmentItem[]>();
    for (const segment of segments) {
      const current = byTrack.get(segment.track) ?? [];
      current.push(segment);
      byTrack.set(segment.track, current);
    }
    for (const [track, trackSegments] of byTrack) {
      const labelDefinitions = segmentLabelDefinitions(schema, track).filter(
        (label) => label.visibility === "ANNOTATOR",
      );
      if (labelDefinitions.length === 0) {
        issues.push(
          timelineIssue(
            episode.episode_id,
            `轨道 ${track} 没有可写入的标注员可见 Schema 标签；片段未转换。`,
          ),
        );
        continue;
      }
      if (labelDefinitions.length > 1) {
        issues.push(
          timelineIssue(
            episode.episode_id,
            `轨道 ${track} 匹配到多个 Schema 标签（${labelDefinitions
              .map((label) => label.label_key)
              .join("、")}），无法安全推断写入目标。`,
          ),
        );
        continue;
      }
      const definition = labelDefinitions[0];
      if (definition === undefined) continue;
      const previousTrack = assignedLabelKeys.get(definition.label_key);
      if (previousTrack !== undefined) {
        issues.push(
          timelineIssue(
            episode.episode_id,
            `轨道 ${track} 与轨道 ${previousTrack} 都映射到标签 ${definition.label_key}；当前契约不支持一个标签承载多个轨道片段。`,
          ),
        );
        continue;
      }
      if (trackSegments.length > 1) {
        issues.push(
          timelineIssue(
            episode.episode_id,
            `轨道 ${track} 有 ${trackSegments.length} 个片段，但标签 ${definition.label_key} 只能承载一个时间片段；当前契约不支持多片段数组。`,
          ),
        );
        continue;
      }
      const segment = trackSegments[0];
      if (!segment) continue;
      const startNs = relativeSecondsToNs(
        segment.startSeconds,
        episode.start_time_ns,
      );
      const endNs = relativeSecondsToNs(
        segment.endSeconds,
        episode.start_time_ns,
      );
      if (startNs === null || endNs === null || endNs <= startNs) {
        issues.push(
          timelineIssue(
            episode.episode_id,
            `片段「${segment.label}」无法转换为有效的 Episode 纳秒时间范围。`,
          ),
        );
        continue;
      }
      assignedLabelKeys.set(definition.label_key, track);
      const nextValues = values[episode.episode_id] ?? {};
      values[episode.episode_id] = nextValues;
      if (definition.label_type === "OUTCOME_SPAN") {
        const isFailure =
          segment.track === "l2_failure" || segment.track === "l3_failure";
        const errorCategories = readStringArray(
          definition.value_spec.error_categories,
        );
        if (
          isFailure &&
          (!segment.note?.trim() ||
            (errorCategories !== null &&
              !errorCategories.includes(segment.note)))
        ) {
          issues.push(
            timelineIssue(
              episode.episode_id,
              `失败片段「${segment.label}」的失败原因未匹配 Schema 的 error_category 允许值，片段未转换。`,
            ),
          );
          continue;
        }
        nextValues[definition.label_key] = outcomeValue(
          segment,
          startNs,
          endNs,
        );
      } else {
        nextValues[definition.label_key] = {
          start: String(startNs),
          end: String(endNs),
        } satisfies DraftFieldValue;
        const textDefinitions = segmentTextDefinitions(schema, track).filter(
          (label) => label.visibility === "ANNOTATOR",
        );
        if (segment.label.trim() !== "" && textDefinitions.length === 1) {
          const textDefinition = textDefinitions[0];
          if (textDefinition)
            nextValues[textDefinition.label_key] = segment.label;
        } else if (segment.label.trim() !== "" && textDefinitions.length > 1) {
          issues.push(
            timelineIssue(
              episode.episode_id,
              `轨道 ${track} 的片段名称无法在多个文本标签间安全分配。`,
            ),
          );
        }
      }
    }
  }
  return { values, issues };
}

export interface TrackLaneDef {
  key: TrackKey;
  label: string;
  accent: string;
  bgTint: string;
  badgeColor: string;
}

export const TRACK_LANE_DEFS: readonly TrackLaneDef[] = [
  {
    key: "L1",
    label: "L1 任务层",
    accent: "#d97706",
    bgTint: "rgba(245, 158, 11, 0.22)",
    badgeColor: "gold",
  },
  {
    key: "L2",
    label: "L2 动作内容层",
    accent: "#2563eb",
    bgTint: "rgba(37, 99, 235, 0.22)",
    badgeColor: "blue",
  },
  {
    key: "L3",
    label: "L3 动作细则层",
    accent: "#7c3aed",
    bgTint: "rgba(124, 58, 237, 0.22)",
    badgeColor: "purple",
  },
  {
    key: "l2_success",
    label: "L2 成功帧轨道",
    accent: "#16a34a",
    bgTint: "rgba(22, 163, 74, 0.25)",
    badgeColor: "success",
  },
  {
    key: "l2_failure",
    label: "L2 失败帧轨道",
    accent: "#dc2626",
    bgTint: "rgba(220, 38, 38, 0.25)",
    badgeColor: "error",
  },
  {
    key: "l3_success",
    label: "L3 成功帧轨道",
    accent: "#059669",
    bgTint: "rgba(5, 150, 105, 0.25)",
    badgeColor: "success",
  },
  {
    key: "l3_failure",
    label: "L3 失败帧轨道",
    accent: "#e11d48",
    bgTint: "rgba(225, 29, 72, 0.25)",
    badgeColor: "error",
  },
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
  startFrame: number,
  endFrame: number,
  existing: readonly TrackSegmentItem[],
  excludeId?: string,
  fps = 30,
): string | null {
  // 帧区间采用闭区间语义：F48~F60 后面只能从 F61 开始，F60/F60 算重叠。
  if (endFrame < startFrame) return "区间校验失败：结束帧必须大于等于起始帧";

  // 1. 层级包含校验：L3 动作细则必须落在已标注的 L2 动作内容区间内
  if (track === "L3") {
    const l2Segments = existing.filter((s) => s.track === "L2");
    const parentL2 = l2Segments.find((s) => {
      const range = getTrackFrameRange(s, fps);
      return startFrame >= range.startFrame && endFrame <= range.endFrame;
    });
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
    const range = getTrackFrameRange(seg, fps);
    if (startFrame <= range.endFrame && endFrame >= range.startFrame) {
      const targetLane =
        TRACK_LANE_DEFS.find((d) => d.key === seg.track)?.label ?? seg.track;
      return `区间校验失败：与「${targetLane}」中的片段「${seg.label}」(F${range.startFrame}~F${range.endFrame}) 存在重叠（帧区间为闭区间，下一段必须从上一段结束帧+1开始）`;
    }
  }
  return null;
}
