"""数据与媒体脱敏审计应用层用例（V61-023）。

## 职责

1. 编排领域脱敏审计规则与平台审计日志（`audit_logs`）及事务 outbox（`outbox_events`）。
2. 提供标准化审计入库方法 `audit_and_record_redaction`：
   - 输入数据或元数据；
   - 领域计算检出项并产出脱敏结果；
   - 若发现敏感字段，向 `audit_logs` 与 `outbox_events` 写入
     `privacy.redaction.recorded`（留痕类，dispatch=False）；
   - 返回干净脱敏后的数据与完整报告。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

from app.application.audit import AuditRepository, OutboxRepository, record_change
from app.domain.governance.redaction_audit import (
    RedactionAuditReport,
    audit_and_redact,
)
from app.domain.identity.models import ProjectScope

#: 脱敏审计事件类型（留痕类，R-13 规范：必须是字面量常量）
PRIVACY_REDACTION_RECORDED_EVENT: Final[str] = "privacy.redaction.recorded"
_RESOURCE_TYPE: Final[str] = "DATA_REDACTION"


class RedactionAuditUseCases:
    """脱敏审计应用层服务。"""

    def __init__(
        self,
        audit: AuditRepository,
        outbox: OutboxRepository,
    ) -> None:
        self._audit = audit
        self._outbox = outbox

    def inspect_and_sanitize(
        self,
        data: Any,
        *,
        field_path: str = "",
    ) -> RedactionAuditReport:
        """只读纯计算：对输入数据进行敏感信息扫描与脱敏，不写审计（用于只读预览）。"""
        return audit_and_redact(data, field_path=field_path)

    def audit_and_record_redaction(
        self,
        scope: ProjectScope,
        *,
        resource_id: UUID,
        resource_type: str,
        data: Any,
        action: str = "REDACTION_AUDIT",
        request_id: str | None = None,
        extra_details: Mapping[str, object] | None = None,
    ) -> RedactionAuditReport:
        """对资源数据进行脱敏审计并同事务留痕。

        - 若存在敏感项：写入一条 `privacy.redaction.recorded` 审计记录与 outbox 留痕事件。
        - 审计 details 只包含分类与掩码摘要，绝不泄露敏感明文。
        - 始终返回包含清洗后数据（sanitized_data）与审计报告（report）。
        """
        report = audit_and_redact(data)

        if report.has_redactions:
            details: dict[str, object] = report.to_audit_details()
            if extra_details:
                details.update(extra_details)

            now = datetime.now(UTC)
            record_change(
                self._audit,
                self._outbox,
                scope,
                resource_type=resource_type or _RESOURCE_TYPE,
                resource_id=resource_id,
                action=action,
                from_status=None,
                to_status=None,
                reason=f"检测并脱敏 {report.redacted_field_count} 处敏感字段",
                request_id=request_id,
                details=details,
                event_type=PRIVACY_REDACTION_RECORDED_EVENT,
                event_payload={
                    "resource_type": resource_type or _RESOURCE_TYPE,
                    "resource_id": str(resource_id),
                    "action": action,
                    "redacted_field_count": report.redacted_field_count,
                    "categories": [c.value for c in report.categories_detected],
                },
                occurred_at=now,
                dispatch=False,  # 留痕类事件
            )

        return report


__all__ = [
    "PRIVACY_REDACTION_RECORDED_EVENT",
    "RedactionAuditUseCases",
]
