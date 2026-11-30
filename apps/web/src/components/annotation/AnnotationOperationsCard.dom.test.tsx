import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { annotationApi } from "../../services/annotation";
import { AnnotationOperationsCard } from "./AnnotationOperationsCard";

describe("AnnotationOperationsCard", () => {
  const projectId = "ac18c7cd-604c-4725-bd84-db4b3e80dc61";

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("渲染运营快照的四项指标", async () => {
    vi.spyOn(annotationApi, "getOperationsSnapshot").mockResolvedValueOnce({
      project_id: projectId,
      approved_last_hour: 42,
      backflow_pending: 7,
      honeypot_paused: 2,
      overdue_tasks: 3,
      window_start: "2026-11-30T12:00:00Z",
      generated_at: "2026-11-30T13:00:00Z",
    });

    render(<AnnotationOperationsCard projectId={projectId} />);

    await waitFor(() => {
      expect(screen.getByText("42")).toBeInTheDocument();
      expect(screen.getByText("7")).toBeInTheDocument();
      expect(screen.getByText("2")).toBeInTheDocument();
      expect(screen.getByText("3")).toBeInTheDocument();
    });

    expect(screen.getByText("近 1 小时审核通过量")).toBeInTheDocument();
    expect(screen.getByText("待转换回流案例")).toBeInTheDocument();
    expect(screen.getByText("黄金题熔断暂停标注员")).toBeInTheDocument();
    expect(screen.getByText("逾期未完成任务")).toBeInTheDocument();
  });

  it("支持点击刷新快照", async () => {
    const mock = vi
      .spyOn(annotationApi, "getOperationsSnapshot")
      .mockResolvedValueOnce({
        project_id: projectId,
        approved_last_hour: 10,
        backflow_pending: 0,
        honeypot_paused: 0,
        overdue_tasks: 0,
        window_start: "2026-11-30T12:00:00Z",
        generated_at: "2026-11-30T13:00:00Z",
      })
      .mockResolvedValueOnce({
        project_id: projectId,
        approved_last_hour: 15,
        backflow_pending: 1,
        honeypot_paused: 0,
        overdue_tasks: 0,
        window_start: "2026-11-30T12:00:00Z",
        generated_at: "2026-11-30T13:00:00Z",
      });

    render(<AnnotationOperationsCard projectId={projectId} />);

    await waitFor(() => {
      expect(screen.getByText("10")).toBeInTheDocument();
    });

    const refreshBtn = screen.getByRole("button", { name: /刷新快照/i });
    await userEvent.click(refreshBtn);

    await waitFor(() => {
      expect(mock).toHaveBeenCalledTimes(2);
      expect(screen.getByText("15")).toBeInTheDocument();
    });
  });
});
