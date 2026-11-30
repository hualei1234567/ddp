/**
 * 项目级标注运营快照前端类型（V61-018）。
 *
 * 对应后端 AnnotationOperationsSnapshotOut 与 OpenAPI 契约 1.46.0。
 */
export interface AnnotationOperationsSnapshot {
  project_id: string;
  approved_last_hour: number;
  backflow_pending: number;
  honeypot_paused: number;
  overdue_tasks: number;
  window_start: string;
  generated_at: string;
}
