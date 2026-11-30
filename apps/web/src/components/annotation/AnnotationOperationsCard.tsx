/**
 * 项目级标注运营快照看板组件（V61-018，只读）。
 *
 * 覆盖四维指标：
 * 1. 近 1 小时审核通过量（approved_last_hour）
 * 2. 待转换回流案例积压（backflow_pending）
 * 3. 黄金题熔断暂停标注员数（honeypot_paused）
 * 4. 逾期未完成标注任务数（overdue_tasks）
 *
 * 状态覆盖：Loading / Stale / Error / Normal。
 */
import {
  AlertOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  InboxOutlined,
  ReloadOutlined,
} from "@ant-design/icons";
import { Button, Card, Col, Row, Space, Statistic, Typography } from "antd";
import { useCallback } from "react";

import { useRequest } from "../../hooks/useRequest";
import { annotationApi } from "../../services/annotation";
import { formatDateTime, formatTimestamp } from "../../services/format";
import ApiErrorState from "../ui/ApiErrorState";

export interface AnnotationOperationsCardProps {
  projectId: string;
}

export function AnnotationOperationsCard({ projectId }: AnnotationOperationsCardProps) {
  const load = useCallback(
    (signal: AbortSignal) => annotationApi.getOperationsSnapshot(projectId, { signal }),
    [projectId],
  );
  const request = useRequest(load);

  if (request.error && request.data === null) {
    return <ApiErrorState error={request.error} onRetry={request.reload} />;
  }

  const snapshot = request.data;

  return (
    <Card
      size="small"
      title="项目标注运营实时快照（SLO 看板）"
      extra={
        <Space wrap>
          {snapshot?.window_start && (
            <Typography.Text type="secondary">
              统计窗口自 {formatDateTime(snapshot.window_start)}
            </Typography.Text>
          )}
          <Typography.Text type="secondary">
            更新于 {formatTimestamp(request.updatedAt)}
          </Typography.Text>
          <Button
            icon={<ReloadOutlined />}
            loading={request.refreshing}
            onClick={request.reload}
            size="small"
          >
            刷新快照
          </Button>
        </Space>
      }
    >
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} md={6}>
          <Card size="small" bordered={false} style={{ background: "#f6ffed" }}>
            <Statistic
              title="近 1 小时审核通过量"
              value={snapshot?.approved_last_hour ?? 0}
              loading={request.loading && snapshot === null}
              prefix={<CheckCircleOutlined style={{ color: "#52c41a" }} />}
              suffix="条"
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card size="small" bordered={false} style={{ background: "#e6f7ff" }}>
            <Statistic
              title="待转换回流案例"
              value={snapshot?.backflow_pending ?? 0}
              loading={request.loading && snapshot === null}
              prefix={<InboxOutlined style={{ color: "#1890ff" }} />}
              suffix="个"
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card
            size="small"
            bordered={false}
            style={{
              background:
                (snapshot?.honeypot_paused ?? 0) > 0 ? "#fff1f0" : "#fafafa",
            }}
          >
            <Statistic
              title="黄金题熔断暂停标注员"
              value={snapshot?.honeypot_paused ?? 0}
              loading={request.loading && snapshot === null}
              valueStyle={{
                color: (snapshot?.honeypot_paused ?? 0) > 0 ? "#cf1322" : "inherit",
              }}
              prefix={<AlertOutlined style={{ color: "#faad14" }} />}
              suffix="人"
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card
            size="small"
            bordered={false}
            style={{
              background:
                (snapshot?.overdue_tasks ?? 0) > 0 ? "#fffbe6" : "#fafafa",
            }}
          >
            <Statistic
              title="逾期未完成任务"
              value={snapshot?.overdue_tasks ?? 0}
              loading={request.loading && snapshot === null}
              valueStyle={{
                color: (snapshot?.overdue_tasks ?? 0) > 0 ? "#d46b08" : "inherit",
              }}
              prefix={<ClockCircleOutlined style={{ color: "#fa8c16" }} />}
              suffix="个"
            />
          </Card>
        </Col>
      </Row>
    </Card>
  );
}
