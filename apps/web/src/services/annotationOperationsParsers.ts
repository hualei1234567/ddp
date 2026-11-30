/**
 * 标注运营快照解析器（V61-018）。
 *
 * 严格校验后端返回的数字与时间戳格式，不放过空值或非法类型。
 */
import type { AnnotationOperationsSnapshot } from "../types/annotationOperations";
import {
  asRecord,
  readInteger,
  readString,
  readUuid,
} from "./validation";

export function parseAnnotationOperationsSnapshot(
  value: unknown,
): AnnotationOperationsSnapshot {
  const record = asRecord(value, "标注运营快照响应");

  return {
    project_id: readUuid(record, "project_id", "project_id"),
    approved_last_hour: readInteger(
      record,
      "approved_last_hour",
      "approved_last_hour",
    ),
    backflow_pending: readInteger(
      record,
      "backflow_pending",
      "backflow_pending",
    ),
    honeypot_paused: readInteger(
      record,
      "honeypot_paused",
      "honeypot_paused",
    ),
    overdue_tasks: readInteger(
      record,
      "overdue_tasks",
      "overdue_tasks",
    ),
    window_start: readString(record, "window_start", "window_start"),
    generated_at: readString(record, "generated_at", "generated_at"),
  };
}
