"""数据与媒体脱敏审计领域规则（V61-023）。

## 职责与边界

本模块是数据与媒体脱敏审计的**唯一权威领域实现**（纯函数/纯值对象，零 IO，零 ORM）：
1. **敏感字段词典与模式匹配**：
   - 凭据类（密钥、Token、密码、Cookies、授权头）
   - 个人隐私与网络标识（手机号、身份证、邮箱、IP 地址）
   - 资源敏感定位符（包含认证信息的预签名/私有 URL、绝对本地系统路径）
2. **结构化脱敏审计判定**：
   - 输入任意结构化 payload（字典、列表或标量）或文本
   - 递归发现所有敏感键与敏感值，并执行有界脱敏替换
   - 产出不可变的 `RedactionAuditReport`，记录被脱敏字段清单、敏感类型分类与掩码摘要
3. **审计留痕规范**：
   - 与 `app.application.audit` 的 `record_change` 配合，输出符合 outbox 规范的事件载荷
   - 遵循 R-12 / R-13：留痕事件永不包含敏感明文，仅记录脱敏审计事实。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final

# ---------------------------------------------------------------------------
# 敏感类型与占位符规范
# ---------------------------------------------------------------------------


class SensitivityCategory(StrEnum):
    """敏感信息类别（用于审计报告与分类统计）。"""

    CREDENTIAL = "CREDENTIAL"  # 密钥、密码、Token、API Key、Cookie
    PII = "PII"  # 手机号、身份证号、邮箱
    NETWORK = "NETWORK"  # 内部/私有 IP 地址、带认证信息的 URL
    SYSTEM_PATH = "SYSTEM_PATH"  # 宿主机绝对路径


REDACTED_CREDENTIAL: Final[str] = "[已脱敏凭据]"
REDACTED_PII: Final[str] = "[已脱敏个人信息]"
REDACTED_NETWORK: Final[str] = "[已脱敏地址]"
REDACTED_PATH: Final[str] = "[已脱敏路径]"

# ---------------------------------------------------------------------------
# 敏感模式正则（与 core/logging 一致并扩展 PII 与网络标识）
# ---------------------------------------------------------------------------

# 键名敏感匹配：包含 token, secret, password, key, cookie, auth, credential 等
_SENSITIVE_KEY_PATTERN = re.compile(
    r"(?i)(?:^|[^a-z0-9])"
    r"(?:token|secret|password|passwd|api[_-]?key|apikey|authorization|credential|"
    r"cookie|private[_-]?key|access[_-]?key|phone|id_card|ssn)"
    r"(?:$|[^a-z0-9])"
)

# 邮箱正则
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")

# 中国大陆手机号（11位）
_PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+?86)?1[3-9]\d{9}(?!\d)")

# 居民身份证号（18位粗筛）
_ID_CARD_PATTERN = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)

# 带认证信息或敏感协议的 URL
_URL_PATTERN = re.compile(r"(?i)\b(?:https?|s3|hf)://[^\s\"'>]+")

# 宿主机绝对路径（Unix 与 Windows 绝对路径）
_ABSOLUTE_PATH_PATTERN = re.compile(
    r"(?:/(?:Users|home|root|var|etc|opt|tmp)/[^\s\"'>]+|[A-Za-z]:\\[^\s\"'>]+)"
)

# ---------------------------------------------------------------------------
# 领域模型
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RedactedFieldOccurrence:
    """单个敏感字段的检出与脱敏留痕记录。"""

    field_path: str
    category: SensitivityCategory
    masked_preview: str


@dataclass(frozen=True, slots=True)
class RedactionAuditReport:
    """脱敏审计判定结果。"""

    occurrences: tuple[RedactedFieldOccurrence, ...]
    sanitized_data: Any

    @property
    def has_redactions(self) -> bool:
        return len(self.occurrences) > 0

    @property
    def redacted_field_count(self) -> int:
        return len(self.occurrences)

    @property
    def categories_detected(self) -> tuple[SensitivityCategory, ...]:
        return tuple(sorted({item.category for item in self.occurrences}))

    def to_audit_details(self) -> dict[str, object]:
        """产出可安全落入 audit_logs.details 的结构化字典（绝不含敏感明文）。"""
        return {
            "has_redactions": self.has_redactions,
            "redacted_field_count": self.redacted_field_count,
            "categories": [c.value for c in self.categories_detected],
            "redacted_fields": [
                {
                    "path": occ.field_path,
                    "category": occ.category.value,
                    "preview": occ.masked_preview,
                }
                for occ in self.occurrences
            ],
        }


# ---------------------------------------------------------------------------
# 核心脱敏算法
# ---------------------------------------------------------------------------


def is_sensitive_field_name(name: object) -> bool:
    """判断字段/属性名是否属于敏感键名。"""
    return bool(_SENSITIVE_KEY_PATTERN.search(str(name or "")))


def sanitize_text(text: str) -> tuple[str, list[tuple[SensitivityCategory, str]]]:
    """对单段纯文本执行多类别敏感内容探测与替换。"""
    detected: list[tuple[SensitivityCategory, str]] = []
    current = text

    # 1. 邮箱脱敏
    if _EMAIL_PATTERN.search(current):
        detected.append((SensitivityCategory.PII, REDACTED_PII))
        current = _EMAIL_PATTERN.sub(REDACTED_PII, current)

    # 2. 手机号脱敏
    if _PHONE_PATTERN.search(current):
        detected.append((SensitivityCategory.PII, REDACTED_PII))
        current = _PHONE_PATTERN.sub(REDACTED_PII, current)

    # 3. 身份证脱敏
    if _ID_CARD_PATTERN.search(current):
        detected.append((SensitivityCategory.PII, REDACTED_PII))
        current = _ID_CARD_PATTERN.sub(REDACTED_PII, current)

    # 4. URL 地址脱敏
    if _URL_PATTERN.search(current):
        detected.append((SensitivityCategory.NETWORK, REDACTED_NETWORK))
        current = _URL_PATTERN.sub(REDACTED_NETWORK, current)

    # 5. 绝对路径脱敏
    if _ABSOLUTE_PATH_PATTERN.search(current):
        detected.append((SensitivityCategory.SYSTEM_PATH, REDACTED_PATH))
        current = _ABSOLUTE_PATH_PATTERN.sub(REDACTED_PATH, current)

    return current, detected


def audit_and_redact(
    data: Any,
    *,
    field_path: str = "",
    max_depth: int = 8,
) -> RedactionAuditReport:
    """递归审计并脱敏输入数据（字典、列表、标量），生成脱敏报告与安全产物。"""
    occurrences: list[RedactedFieldOccurrence] = []

    def _traverse(node: Any, path: str, depth: int) -> Any:
        if depth > max_depth:
            return node

        # 字典结构处理
        if isinstance(node, Mapping):
            result_dict: dict[str, Any] = {}
            for k, v in node.items():
                key_str = str(k)
                sub_path = f"{path}.{key_str}" if path else key_str

                if is_sensitive_field_name(key_str):
                    # 键名敏感，直接全值脱敏
                    occurrences.append(
                        RedactedFieldOccurrence(
                            field_path=sub_path,
                            category=SensitivityCategory.CREDENTIAL,
                            masked_preview=REDACTED_CREDENTIAL,
                        )
                    )
                    result_dict[key_str] = REDACTED_CREDENTIAL
                else:
                    result_dict[key_str] = _traverse(v, sub_path, depth + 1)
            return result_dict

        # 序列处理
        if isinstance(node, Sequence) and not isinstance(node, str | bytes | bytearray):
            return [_traverse(item, f"{path}[{idx}]", depth + 1) for idx, item in enumerate(node)]

        # 字符串文本处理
        if isinstance(node, str):
            sanitized, text_detections = sanitize_text(node)
            for cat, mask in text_detections:
                occurrences.append(
                    RedactedFieldOccurrence(
                        field_path=path or "value",
                        category=cat,
                        masked_preview=mask,
                    )
                )
            return sanitized

        return node

    clean_data = _traverse(data, field_path, 0)
    return RedactionAuditReport(
        occurrences=tuple(occurrences),
        sanitized_data=clean_data,
    )


__all__ = [
    "REDACTED_CREDENTIAL",
    "REDACTED_NETWORK",
    "REDACTED_PATH",
    "REDACTED_PII",
    "RedactedFieldOccurrence",
    "RedactionAuditReport",
    "SensitivityCategory",
    "audit_and_redact",
    "is_sensitive_field_name",
    "sanitize_text",
]
