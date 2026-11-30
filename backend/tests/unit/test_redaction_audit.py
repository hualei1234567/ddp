"""脱敏审计领域与应用服务测试（V61-023）。"""

from __future__ import annotations

from unittest.mock import MagicMock
from uuid import uuid4

from app.application.governance.redaction_audit import (
    PRIVACY_REDACTION_RECORDED_EVENT,
    RedactionAuditUseCases,
)
from app.domain.governance.redaction_audit import (
    REDACTED_CREDENTIAL,
    REDACTED_NETWORK,
    REDACTED_PATH,
    REDACTED_PII,
    SensitivityCategory,
    audit_and_redact,
    is_sensitive_field_name,
    sanitize_text,
)
from app.domain.identity.models import ProjectScope


def test_is_sensitive_field_name() -> None:
    # 命中敏感词
    assert is_sensitive_field_name("api_key")
    assert is_sensitive_field_name("apiKey")
    assert is_sensitive_field_name("password")
    assert is_sensitive_field_name("token")
    assert is_sensitive_field_name("secret")
    assert is_sensitive_field_name("cookie")
    assert is_sensitive_field_name("authorization")
    assert is_sensitive_field_name("user_phone")
    assert is_sensitive_field_name("id_card")

    # 安全字段名
    assert not is_sensitive_field_name("username")
    assert not is_sensitive_field_name("status")
    assert not is_sensitive_field_name("task_id")
    assert not is_sensitive_field_name("created_at")


def test_sanitize_text_pii_and_network() -> None:
    # 手机号脱敏
    text1, det1 = sanitize_text("联系电话 13812345678 请注意")
    assert "13812345678" not in text1
    assert REDACTED_PII in text1
    assert any(c == SensitivityCategory.PII for c, _ in det1)

    # 邮箱脱敏
    text2, det2 = sanitize_text("联系邮箱 test.user@example.com 处理")
    assert "test.user@example.com" not in text2
    assert REDACTED_PII in text2

    # URL 脱敏
    text3, det3 = sanitize_text("下载地址 https://s3.amazonaws.com/my-bucket/secret?token=abc")
    assert "https://" not in text3
    assert REDACTED_NETWORK in text3

    # 绝对路径脱敏
    text4, det4 = sanitize_text("本地路径 /Users/hualei/data/file.bin 丢失")
    assert "/Users/hualei" not in text4
    assert REDACTED_PATH in text4


def test_audit_and_redact_nested_dict() -> None:
    raw_payload = {
        "project_name": "robotics-nav",
        "access_token": "secret_token_123456",
        "config": {
            "db_password": "super-secret-pw",
            "contact_email": "ops@deepmind.com",
            "log_path": "/var/log/app/trace.log",
        },
        "tags": ["prod", "v1.0"],
    }

    report = audit_and_redact(raw_payload)

    assert report.has_redactions
    assert report.redacted_field_count >= 4
    assert SensitivityCategory.CREDENTIAL in report.categories_detected
    assert SensitivityCategory.PII in report.categories_detected
    assert SensitivityCategory.SYSTEM_PATH in report.categories_detected

    clean = report.sanitized_data
    assert clean["project_name"] == "robotics-nav"
    assert clean["access_token"] == REDACTED_CREDENTIAL
    assert clean["config"]["db_password"] == REDACTED_CREDENTIAL
    assert REDACTED_PII in clean["config"]["contact_email"]
    assert REDACTED_PATH in clean["config"]["log_path"]
    assert clean["tags"] == ["prod", "v1.0"]

    # 审计 details 不含明文
    details = report.to_audit_details()
    assert details["has_redactions"] is True
    assert details["redacted_field_count"] >= 4
    details_str = str(details)
    assert "secret_token_123456" not in details_str
    assert "super-secret-pw" not in details_str


def test_redaction_audit_use_case_records_change() -> None:
    audit_repo = MagicMock()
    outbox_repo = MagicMock()

    use_case = RedactionAuditUseCases(audit=audit_repo, outbox=outbox_repo)

    scope = ProjectScope(project_id=uuid4(), actor_id=uuid4())
    resource_id = uuid4()

    # 1. 包含敏感信息的数据，触发留痕
    report = use_case.audit_and_record_redaction(
        scope,
        resource_id=resource_id,
        resource_type="UPLOAD_SESSION",
        data={"s3_url": "s3://bucket/key?auth=foo", "user_key": "my-secret-key-123"},
        action="UPLOAD_INSPECT",
    )

    assert report.has_redactions
    assert audit_repo.record.call_count == 1
    assert outbox_repo.enqueue.call_count == 1

    # 验证 outbox 事件属性
    _, call_kwargs = outbox_repo.enqueue.call_args
    event = outbox_repo.enqueue.call_args[0][1]
    assert event.event_type == PRIVACY_REDACTION_RECORDED_EVENT
    assert event.dispatch is False
    assert event.aggregate_id == resource_id
    assert event.payload["action"] == "UPLOAD_INSPECT"
    assert "my-secret-key-123" not in str(event.payload)

    # 2. 不含敏感信息的数据，不触发留痕
    audit_repo.reset_mock()
    outbox_repo.reset_mock()

    clean_report = use_case.audit_and_record_redaction(
        scope,
        resource_id=resource_id,
        resource_type="UPLOAD_SESSION",
        data={"status": "ACTIVE", "item_count": 10},
    )
    assert not clean_report.has_redactions
    assert audit_repo.record.call_count == 0
    assert outbox_repo.enqueue.call_count == 0
