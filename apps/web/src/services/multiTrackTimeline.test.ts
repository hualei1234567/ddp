import { describe, expect, it } from "vitest";

import { annotationSchemaFixture } from "./__fixtures__/annotationFixtures";
import {
  getTrackFrameRange,
  mergeTimelineSegmentsIntoValues,
  parseTrackSegments,
  validateTrackOverlap,
  type TrackSegmentItem,
} from "./multiTrackTimeline";

const episode = {
  episode_id: "episode-1",
  start_time_ns: "1000000000",
};

const semanticSchema = {
  ...annotationSchemaFixture,
  labels: [
    {
      ...annotationSchemaFixture.labels[0]!,
      label_key: "task_label",
      label_type: "STRING" as const,
      level: "SEMANTIC_TASK" as const,
      required: false,
    },
    {
      ...annotationSchemaFixture.labels[2]!,
      label_key: "task_span",
      label_type: "TIME_RANGE" as const,
      level: "SEMANTIC_TASK" as const,
      required: false,
    },
    {
      ...annotationSchemaFixture.labels[2]!,
      label_key: "outcome_span",
      label_type: "OUTCOME_SPAN" as const,
      level: "SEMANTIC_TASK" as const,
      required: false,
      value_spec: {
        outcome_values: ["SUCCESS", "FAILURE"],
        error_categories: ["manipulation"],
      },
    },
  ],
};

describe("多轨片段与正式标注草稿接线", () => {
  it("把语义轨道片段转换为现有标签的绝对纳秒区间", () => {
    const result = mergeTimelineSegmentsIntoValues(
      semanticSchema,
      [episode],
      { [episode.episode_id]: {} },
      {
        [episode.episode_id]: [
          {
            id: "task-1",
            track: "L1",
            label: "整理桌面",
            startSeconds: 1,
            endSeconds: 2,
          },
          {
            id: "outcome-1",
            track: "l2_success",
            label: "抓取成功",
            startSeconds: 3,
            endSeconds: 4,
          },
        ],
      },
    );

    expect(result.issues).toEqual([]);
    expect(result.values[episode.episode_id]?.task_span).toEqual({
      start: "2000000000",
      end: "3000000000",
    });
    expect(result.values[episode.episode_id]?.task_label).toBe("整理桌面");
    expect(
      JSON.parse(String(result.values[episode.episode_id]?.outcome_span)),
    ).toEqual({
      start_time_ns: 4000000000,
      end_time_ns: 5000000000,
      outcome: "SUCCESS",
    });
  });

  it("失败轨道只有匹配 Schema 的 error_category 才能转换", () => {
    const valid = mergeTimelineSegmentsIntoValues(
      semanticSchema,
      [episode],
      { [episode.episode_id]: {} },
      {
        [episode.episode_id]: [
          {
            id: "failure-1",
            track: "l2_failure",
            label: "操作失败",
            startSeconds: 3,
            endSeconds: 4,
            note: "manipulation",
          },
        ],
      },
    );
    expect(valid.issues).toEqual([]);
    expect(
      JSON.parse(String(valid.values[episode.episode_id]?.outcome_span)),
    ).toMatchObject({
      outcome: "FAILURE",
      error_category: "manipulation",
    });

    const invalid = mergeTimelineSegmentsIntoValues(
      semanticSchema,
      [episode],
      { [episode.episode_id]: {} },
      {
        [episode.episode_id]: [
          {
            id: "failure-2",
            track: "l2_failure",
            label: "操作失败",
            startSeconds: 3,
            endSeconds: 4,
            note: "抓空 / 未闭合",
          },
        ],
      },
    );
    expect(invalid.issues[0]?.message).toContain("error_category");
  });

  it("多个片段不会被静默压成一个标签值", () => {
    const segments: TrackSegmentItem[] = [
      { id: "a", track: "L1", label: "第一段", startSeconds: 1, endSeconds: 2 },
      { id: "b", track: "L1", label: "第二段", startSeconds: 3, endSeconds: 4 },
    ];
    const result = mergeTimelineSegmentsIntoValues(
      semanticSchema,
      [episode],
      { [episode.episode_id]: {} },
      { [episode.episode_id]: segments },
    );
    expect(result.issues[0]?.field).toBe("episode-1.__timeline__");
    expect(result.issues[0]?.message).toContain("只能承载一个时间片段");
  });

  it("一次性迁移只接受结构完整的旧片段", () => {
    expect(
      parseTrackSegments([
        {
          id: "ok",
          track: "L2",
          label: "动作",
          startSeconds: 0,
          endSeconds: 1,
        },
      ]),
    ).toHaveLength(1);
    expect(
      parseTrackSegments([
        {
          id: "bad",
          track: "unknown",
          label: "动作",
          startSeconds: 0,
          endSeconds: 1,
        },
      ]),
    ).toBeNull();
  });
});

const segment = (startFrame: number, endFrame: number): TrackSegmentItem => ({
  id: `${startFrame}-${endFrame}`,
  track: "l2_success",
  label: "已有标注",
  startSeconds: startFrame / 30,
  endSeconds: endFrame / 30,
  startFrame,
  endFrame,
});

describe("多轨道帧区间校验", () => {
  it("允许相邻闭区间从上一段结束帧加一开始", () => {
    expect(
      validateTrackOverlap(
        "l2_failure",
        61,
        70,
        [segment(48, 60)],
        undefined,
        30,
      ),
    ).toBeNull();
  });

  it("拒绝共享边界帧，避免 60/60 重叠", () => {
    const error = validateTrackOverlap(
      "l2_failure",
      60,
      70,
      [segment(48, 60)],
      undefined,
      30,
    );
    expect(error).toContain("F48~F60");
    expect(error).toContain("下一段必须从上一段结束帧+1开始");
  });

  it("兼容旧草稿并按 fps 推导帧范围", () => {
    expect(
      getTrackFrameRange(
        {
          id: "legacy",
          track: "L2",
          label: "旧草稿",
          startSeconds: 48 / 30,
          endSeconds: 60 / 30,
        },
        30,
      ),
    ).toEqual({ startFrame: 48, endFrame: 60 });
  });
});
