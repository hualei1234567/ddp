"""账号凭据、密码强度与登录锁定（纯领域规则，不依赖 Web / ORM / 加密库）。

设计取舍
--------
1. **邮箱规范化**：统一 ``strip`` + 小写（仅 ASCII 部分交给 ``str.lower``）。
   DDP 面向国内团队，邮箱域不区分大小写；保留大小写只会制造"同一人两个账号"。
2. **密码策略以长度为主**（NIST SP 800-63B / OWASP 一致口径）：
   下限 10 码位、上限 128 码位；拒绝全同字符、常见弱口令、以及"密码等于邮箱
   本地部分"。**不**强制大小写数字符号混排——那只会诱导 ``Passw0rd!`` 类弱密码。
3. **锁定策略**：连续 5 次失败锁定 15 分钟。计数与到期时间落库（不在内存），
   多副本部署时口径一致。
4. 本模块只裁决"能不能登录"，不负责哈希与令牌——那属于基础设施层。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.domain.identity.errors import (
    AccountLockedError,
    InvalidEmailError,
    WeakPasswordError,
)

EMAIL_MAX_LENGTH = 254
PASSWORD_MIN_LENGTH = 10
PASSWORD_MAX_LENGTH = 128
MAX_FAILED_LOGIN_ATTEMPTS = 5
LOGIN_LOCKOUT_DURATION = timedelta(minutes=15)

# 保守的形态校验：只要求"有本地部分、有 @、域名里有至少一个点"。
# 不用 RFC 5322 全量正则——它既难读又会误杀合法地址，真正的可达性只能靠发信验证。
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# 常见弱口令（小写比较）。这里只挡最扩散的一批；真正的防线是长度与锁定策略。
_COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password123",
        "passw0rd",
        "1234567890",
        "12345678901",
        "123456789012",
        "qwertyuiop",
        "qwerty123456",
        "administrator",
        "letmein1234",
        "iloveyou123",
        "welcome12345",
        "abc123456789",
        "changeme1234",
    }
)


def normalize_email(raw: str) -> str:
    """规范化并校验邮箱；非法时抛 :class:`InvalidEmailError`。"""
    if not isinstance(raw, str):
        raise InvalidEmailError("邮箱必须是字符串")
    value = raw.strip().lower()
    if not value:
        raise InvalidEmailError("邮箱不能为空")
    if len(value) > EMAIL_MAX_LENGTH:
        raise InvalidEmailError(f"邮箱长度不得超过 {EMAIL_MAX_LENGTH} 个字符")
    if not _EMAIL_PATTERN.match(value):
        raise InvalidEmailError("邮箱格式不正确")
    local, _, domain = value.partition("@")
    if not local or domain.startswith(".") or domain.endswith(".") or ".." in value:
        raise InvalidEmailError("邮箱格式不正确")
    return value


def validate_password(raw: str, *, email: str | None = None) -> None:
    """校验密码强度；不通过时抛 :class:`WeakPasswordError`。

    ``email`` 传入时额外拒绝"密码等于邮箱本地部分"这种可猜组合。
    """
    if not isinstance(raw, str):
        raise WeakPasswordError("密码必须是字符串")
    if raw.strip() != raw:
        raise WeakPasswordError("密码首尾不允许空白字符")
    if len(raw) < PASSWORD_MIN_LENGTH:
        raise WeakPasswordError(f"密码至少 {PASSWORD_MIN_LENGTH} 个字符")
    if len(raw) > PASSWORD_MAX_LENGTH:
        raise WeakPasswordError(f"密码不得超过 {PASSWORD_MAX_LENGTH} 个字符")
    if len(set(raw)) == 1:
        raise WeakPasswordError("密码不能是单一字符的重复")
    lowered = raw.lower()
    if lowered in _COMMON_PASSWORDS:
        raise WeakPasswordError("该密码过于常见，请更换")
    if email:
        local_part = email.partition("@")[0].strip().lower()
        if local_part and lowered == local_part:
            raise WeakPasswordError("密码不能与邮箱前缀相同")


@dataclass(frozen=True, slots=True)
class LoginThrottle:
    """账号级登录失败计数与锁定状态。

    落库字段直接映射为 ``users.failed_login_attempts`` / ``users.locked_until``，
    领域层只提供纯计算，不碰数据库。
    """

    failed_attempts: int = 0
    locked_until: datetime | None = None

    def is_locked(self, now: datetime) -> bool:
        return self.locked_until is not None and now < self.locked_until

    def ensure_not_locked(self, now: datetime) -> None:
        if self.is_locked(now):
            remaining = int((self.locked_until - now).total_seconds()) if self.locked_until else 0
            raise AccountLockedError(f"登录失败次数过多，请在 {max(remaining, 1)} 秒后重试")

    def register_failure(self, now: datetime) -> LoginThrottle:
        """记一次失败；达到阈值时进入锁定期并把计数归零。"""
        attempts = self.failed_attempts + 1
        if attempts >= MAX_FAILED_LOGIN_ATTEMPTS:
            return LoginThrottle(failed_attempts=0, locked_until=now + LOGIN_LOCKOUT_DURATION)
        return LoginThrottle(failed_attempts=attempts, locked_until=None)

    @staticmethod
    def register_success() -> LoginThrottle:
        return LoginThrottle(failed_attempts=0, locked_until=None)
