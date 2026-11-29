"""账号凭据领域规则单测：邮箱规范化、密码强度、登录锁定。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from app.domain.identity.credentials import (
    LOGIN_LOCKOUT_DURATION,
    MAX_FAILED_LOGIN_ATTEMPTS,
    LoginThrottle,
    normalize_email,
    validate_password,
)
from app.domain.identity.errors import (
    AccountLockedError,
    InvalidEmailError,
    WeakPasswordError,
)

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Alice@Example.COM ", "alice@example.com"),
        ("bob+tag@sub.example.cn", "bob+tag@sub.example.cn"),
    ],
)
def test_normalize_email_lowercases_and_strips(raw: str, expected: str) -> None:
    assert normalize_email(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "no-at-sign", "a@b", "@example.com", "a@.com", "a@com.", "a@@b.com", "a b@c.com"],
)
def test_normalize_email_rejects_malformed(raw: str) -> None:
    with pytest.raises(InvalidEmailError):
        normalize_email(raw)


def test_normalize_email_rejects_overlong() -> None:
    with pytest.raises(InvalidEmailError):
        normalize_email("a" * 250 + "@example.com")


@pytest.mark.parametrize(
    "password",
    ["short", "123456789", "          ", "aaaaaaaaaaaa", "password123", "PASSWORD123"],
)
def test_weak_passwords_are_rejected(password: str) -> None:
    with pytest.raises(WeakPasswordError):
        validate_password(password)


def test_password_equal_to_email_local_part_is_rejected() -> None:
    with pytest.raises(WeakPasswordError):
        validate_password("alice2026ok", email="alice2026ok@example.com")


def test_strong_password_passes() -> None:
    validate_password("正确的中文密码-2026", email="someone@example.com")


def test_password_too_long_is_rejected() -> None:
    with pytest.raises(WeakPasswordError):
        validate_password("a1" * 65)


def test_throttle_locks_after_threshold_and_resets_counter() -> None:
    throttle = LoginThrottle()
    for _ in range(MAX_FAILED_LOGIN_ATTEMPTS - 1):
        throttle = throttle.register_failure(NOW)
    assert throttle.failed_attempts == MAX_FAILED_LOGIN_ATTEMPTS - 1
    assert throttle.locked_until is None

    throttle = throttle.register_failure(NOW)
    assert throttle.failed_attempts == 0
    assert throttle.locked_until == NOW + LOGIN_LOCKOUT_DURATION
    assert throttle.is_locked(NOW)


def test_lock_expires_automatically() -> None:
    throttle = LoginThrottle(failed_attempts=0, locked_until=NOW + LOGIN_LOCKOUT_DURATION)
    later = NOW + LOGIN_LOCKOUT_DURATION + timedelta(seconds=1)
    assert not throttle.is_locked(later)
    throttle.ensure_not_locked(later)


def test_locked_account_raises_with_remaining_seconds() -> None:
    throttle = LoginThrottle(failed_attempts=0, locked_until=NOW + timedelta(minutes=10))
    with pytest.raises(AccountLockedError) as excited:
        throttle.ensure_not_locked(NOW)
    assert "600" in str(excited.value)


def test_success_resets_throttle() -> None:
    throttle = LoginThrottle.register_success()
    assert throttle.failed_attempts == 0
    assert throttle.locked_until is None
