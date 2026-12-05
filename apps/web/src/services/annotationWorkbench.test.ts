import { describe, expect, it } from "vitest";

import {
  annotationTaskFixture,
  annotationSchemaFixture,
  workbenchDataFixture,
} from "./__fixtures__/annotationFixtures";
import {
  buildWorkbenchRecords,
  hasHiddenRequiredLabels,
  resolveWorkbenchDataSource,
  schemaSnapshotMatches,
} from "./annotationWorkbench";
import type { TrackSegmentItem } from "./multiTrackTimeline";

describe("工作台提交载荷与快照", () => {
  it("按 Episode 生成提交记录并转换标签值", () => {
    const built = buildWorkbenchRecords(workbenchDataFixture, {
      "55555555-5555-7555-8555-555555555555": {
        action: "PICK",
        confidence: "0.75",
        segment: { start: "10", end: "20" },
      },
    });
    expect(built.issues).toEqual([]);
    expect(built.records).toHaveLength(1);
    expect(built.records[0]?.episode_version).toBe(1);
    expect(built.records[0]?.labels.map((label) => label.value)).toEqual([
      "PICK",
      0.75,
      { start_time_ns: 10, end_time_ns: 20, time_domain: "UTC" },
    ]);
  });

  it("把多轨片段并入正式 buildWorkbenchRecords 记录载荷", () => {
    const taskSpan = {
      ...annotationSchemaFixture.labels[2]!,
      label_key: "task_span",
      level: "SEMANTIC_TASK" as const,
      required: false,
    };
    const data = {
      ...workbenchDataFixture,
      schema: {
        ...workbenchDataFixture.schema,
        labels: [workbenchDataFixture.schema.labels[0]!, taskSpan],
      },
      episodes: [
        {
          ...workbenchDataFixture.episodes[0]!,
          start_time_ns: "1000000000",
          end_time_ns: "10000000000",
          duration_ns: "9000000000",
        },
      ],
    };
    const segment: TrackSegmentItem = {
      id: "timeline-1",
      track: "L1",
      label: "整理桌面",
      startSeconds: 1,
      endSeconds: 2,
    };
    const built = buildWorkbenchRecords(
      data,
      { [data.episodes[0]!.episode_id]: { action: "PICK" } },
      { [data.episodes[0]!.episode_id]: [segment] },
    );
    expect(built.issues).toEqual([]);
    expect(built.records[0]?.labels).toContainEqual({
      label_key: "task_span",
      value: {
        start_time_ns: 2000000000,
        end_time_ns: 3000000000,
        time_domain: "UTC",
      },
      source: "HUMAN",
      label_status: "CONFIRMED",
    });
  });

  it("必填标签缺失时不生成记录", () => {
    const built = buildWorkbenchRecords(workbenchDataFixture, {
      "55555555-5555-7555-8555-555555555555": { action: "" },
    });
    expect(built.records).toHaveLength(0);
    expect(built.issues[0]?.field).toBe(
      "55555555-5555-7555-8555-555555555555.action",
    );
  });

  it("Schema 快照与任务冻结值不一致时识别", () => {
    expect(
      schemaSnapshotMatches(annotationTaskFixture, annotationSchemaFixture),
    ).toBe(true);
    expect(
      schemaSnapshotMatches(
        { ...annotationTaskFixture, schema_sha256: "sha256:" + "e".repeat(64) },
        annotationSchemaFixture,
      ),
    ).toBe(false);
    expect(
      schemaSnapshotMatches(annotationTaskFixture, {
        ...annotationSchemaFixture,
        status: "DRAFT",
      }),
    ).toBe(false);
  });

  it("识别当前角色不可见但必填的标签", () => {
    expect(hasHiddenRequiredLabels(annotationSchemaFixture)).toBe(false);
    expect(
      hasHiddenRequiredLabels({
        ...annotationSchemaFixture,
        labels: [
          ...annotationSchemaFixture.labels,
          {
            label_key: "secret",
            label_type: "STRING",
            required: true,
            level: "EPISODE",
            visibility: "GOLD_ONLY",
            description: null,
            value_spec: {},
            quality_rules: [],
          },
        ],
      }),
    ).toBe(true);
  });

  it("优先采用服务端样本集来源分类，未知时不伪造 REAL", () => {
    expect(resolveWorkbenchDataSource(workbenchDataFixture, null)).toBe("REAL");
    expect(resolveWorkbenchDataSource(workbenchDataFixture, "MIXED")).toBe(
      "MIXED",
    );
    expect(
      resolveWorkbenchDataSource(
        { ...workbenchDataFixture, sampleSet: null },
        null,
      ),
    ).toBe("UNKNOWN");
    expect(
      resolveWorkbenchDataSource(
        {
          ...workbenchDataFixture,
          sampleSet: {
            ...workbenchDataFixture.sampleSet!,
            data_source: "UNKNOWN",
          },
        },
        null,
      ),
    ).toBe("UNKNOWN");
  });
});
