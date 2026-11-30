import { describe, expect, it } from "vitest";

import { parseAnnotationOperationsSnapshot } from "./annotationOperationsParsers";

describe("parseAnnotationOperationsSnapshot", () => {
  it("成功解析合法的标注运营快照", () => {
    const raw = {
      project_id: "ac18c7cd-604c-4725-bd84-db4b3e80dc61",
      approved_last_hour: 42,
      backflow_pending: 3,
      honeypot_paused: 1,
      overdue_tasks: 5,
      window_start: "2026-11-30T12:00:00Z",
      generated_at: "2026-11-30T13:00:00Z",
    };

    const parsed = parseAnnotationOperationsSnapshot(raw);
    expect(parsed.project_id).toBe("ac18c7cd-604c-4725-bd84-db4b3e80dc61");
    expect(parsed.approved_last_hour).toBe(42);
    expect(parsed.backflow_pending).toBe(3);
    expect(parsed.honeypot_paused).toBe(1);
    expect(parsed.overdue_tasks).toBe(5);
    expect(parsed.window_start).toBe("2026-11-30T12:00:00Z");
    expect(parsed.generated_at).toBe("2026-11-30T13:00:00Z");
  });

  it("当指标为负数或缺失时抛出契约校验错误", () => {
    expect(() =>
      parseAnnotationOperationsSnapshot({
        project_id: "ac18c7cd-604c-4725-bd84-db4b3e80dc61",
        approved_last_hour: -1,
        backflow_pending: 0,
        honeypot_paused: 0,
        overdue_tasks: 0,
        window_start: "2026-11-30T12:00:00Z",
        generated_at: "2026-11-30T13:00:00Z",
      }),
    ).toThrow();

    expect(() =>
      parseAnnotationOperationsSnapshot({
        project_id: "invalid-uuid",
        approved_last_hour: 0,
        backflow_pending: 0,
        honeypot_paused: 0,
        overdue_tasks: 0,
        window_start: "2026-11-30T12:00:00Z",
        generated_at: "2026-11-30T13:00:00Z",
      }),
    ).toThrow();
  });
});
