"""账号认证用例：注册、密码登录、刷新令牌轮换、登出、改密与管理员账号管理。

与 ``access.py`` 同一口径——业务规则只在这里裁决一次，API 层只做协议适配。
本模块不 import FastAPI / SQLAlchemy / 哈希库，全部通过端口注入。

安全要点（每条都有对应测试）
----------------------------
1. **不区分"邮箱不存在"与"密码错误"**：对外统一 ``invalid_credentials``；
   邮箱不存在时仍执行一次等价的哈希校验，避免用响应时间枚举账号。
2. **刷新令牌只存哈希**，且每次刷新都轮换；旧令牌被再次使用视为窃取，
   整族吊销（RFC 6819 §5.2.2.3 的 refresh token rotation + reuse detection）。
3. **账号停用/锁定优先于密码校验**：锁定期间即使密码正确也不放行。
4. **管理员不能把自己停用或降权**，且系统必须始终保留至少一个启用中的管理员。
5. 改密 / 重置密码会吊销该用户全部刷新令牌，旧设备立即失效。
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.application.identity.pagination import Page, decode_cursor, encode_cursor, normalize_limit
from app.application.identity.ports import (
    AccessTokenIssuer,
    CredentialRepository,
    IssuedAccessToken,
    PasswordHasher,
    RefreshTokenGenerator,
    RefreshTokenRecord,
    RefreshTokenRepository,
    UnitOfWork,
    UserAccount,
    UserSummary,
)
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.domain.identity.credentials import normalize_email, validate_password
from app.domain.identity.errors import (
    AccountDisabledError,
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidDisplayNameError,
    PasswordUnchangedError,
    RefreshTokenInvalidError,
    RefreshTokenReusedError,
)
from app.domain.identity.models import PlatformRole

logger = logging.getLogger("ddp.auth")

# 刷新令牌 30 天：与"不要每次都输入"的体验目标匹配；轮换后每次滑动续期。
REFRESH_TOKEN_TTL = timedelta(days=30)

_USER_STATUSES = ("ACTIVE", "DISABLED")
_DISPLAY_NAME_MAX_LENGTH = 200


@dataclass(frozen=True, slots=True)
class AuthSession:
    """一次成功认证后的完整会话材料。"""

    user: UserSummary
    access_token: str
    access_expires_in: int
    refresh_token: str
    refresh_expires_in: int


@dataclass(frozen=True, slots=True)
class RegistrationConfig:
    registration_open: bool
    bootstrap_required: bool
    bootstrap_token_required: bool


class AuthService:
    def __init__(
        self,
        *,
        credentials: CredentialRepository,
        refresh_tokens: RefreshTokenRepository,
        hasher: PasswordHasher,
        access_tokens: AccessTokenIssuer,
        refresh_generator: RefreshTokenGenerator,
        uow: UnitOfWork,
        registration_enabled: bool = False,
        bootstrap_token: str | None = None,
        refresh_ttl: timedelta = REFRESH_TOKEN_TTL,
        dummy_password_hash: str | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._credentials = credentials
        self._refresh_tokens = refresh_tokens
        self._hasher = hasher
        self._access_tokens = access_tokens
        self._refresh_generator = refresh_generator
        self._uow = uow
        self._registration_enabled = registration_enabled
        self._bootstrap_token = (bootstrap_token or "").strip() or None
        self._refresh_ttl = refresh_ttl
        self._clock = clock or (lambda: datetime.now(UTC))
        # 固定"诱饵哈希"：账号不存在时也跑一次同成本校验，抹平响应时间差异。
        # 由依赖注入一次性算好（scrypt 每算一次约数十毫秒），不要每个请求重算。
        self._dummy_hash = dummy_password_hash or hasher.hash("ddp-timing-equalizer-placeholder")

    # ------------------------------------------------------------------
    # 注册 / 登录
    # ------------------------------------------------------------------

    def registration_config(self) -> RegistrationConfig:
        bootstrap_required = not self._credentials.has_password_account()
        return RegistrationConfig(
            registration_open=self._registration_enabled or bootstrap_required,
            bootstrap_required=bootstrap_required,
            bootstrap_token_required=bootstrap_required and self._bootstrap_token is not None,
        )

    def register(
        self,
        *,
        email: str,
        password: str,
        display_name: str,
        bootstrap_token: str | None = None,
    ) -> AuthSession:
        config = self.registration_config()
        if not config.registration_open:
            raise ForbiddenError("平台未开放自助注册，请联系管理员创建账号")
        if config.bootstrap_token_required and bootstrap_token != self._bootstrap_token:
            raise ForbiddenError("首次初始化管理员需要正确的引导令牌")

        normalized_email = normalize_email(email)
        clean_name = _clean_display_name(display_name)
        validate_password(password, email=normalized_email)
        if self._credentials.email_exists(normalized_email):
            raise EmailAlreadyRegisteredError("该邮箱已被注册")

        role = PlatformRole.ADMIN if config.bootstrap_required else PlatformRole.MEMBER
        now = self._clock()
        account = self._credentials.create_account(
            email=normalized_email,
            display_name=clean_name,
            password_hash=self._hasher.hash(password),
            platform_role=role,
            now=now,
        )
        if role is PlatformRole.ADMIN:
            logger.warning(
                "auth.bootstrap_admin_created user_id=%s —— 首次初始化管理员已创建，"
                "请立即确认该账号归属并关闭自助注册",
                account.user_id,
            )
        session = self._issue_session(account, now=now)
        self._uow.commit()
        logger.info("auth.register_succeeded user_id=%s role=%s", account.user_id, role.value)
        return session

    def login(self, *, email: str, password: str) -> AuthSession:
        normalized_email = normalize_email(email)
        account = self._credentials.find_by_email(normalized_email)
        now = self._clock()

        if account is None or not account.password_hash:
            # 等成本校验，避免"账号是否存在"从响应时间泄漏。
            self._hasher.verify(password, self._dummy_hash)
            raise InvalidCredentialsError("邮箱或密码错误")

        account.throttle.ensure_not_locked(now)
        if account.status != "ACTIVE":
            raise AccountDisabledError("账号已被停用，请联系管理员")

        if not self._hasher.verify(password, account.password_hash):
            throttle = account.throttle.register_failure(now)
            self._credentials.record_login_failure(account.user_id, throttle, now=now)
            self._uow.commit()
            if throttle.locked_until is not None:
                logger.warning("auth.account_locked user_id=%s", account.user_id)
            raise InvalidCredentialsError("邮箱或密码错误")

        self._credentials.record_login_success(account.user_id, now=now)
        if self._hasher.needs_rehash(account.password_hash):
            self._credentials.update_password_hash(
                account.user_id, self._hasher.hash(password), now=now
            )
        refreshed = self._credentials.find_by_id(account.user_id) or account
        session = self._issue_session(refreshed, now=now)
        self._uow.commit()
        logger.info("auth.login_succeeded user_id=%s", account.user_id)
        return session

    # ------------------------------------------------------------------
    # 刷新 / 登出
    # ------------------------------------------------------------------

    def refresh(self, refresh_token: str) -> AuthSession:
        now = self._clock()
        record = self._refresh_tokens.find_by_hash(_hash_refresh_token(refresh_token))
        if record is None:
            raise RefreshTokenInvalidError("刷新令牌无效，请重新登录")

        if record.revoked_at is not None:
            # 已轮换的令牌再次出现：要么客户端并发刷新，要么令牌被窃取。
            # 两种情况的正确处置都是吊销整族并强制重新登录。
            self._refresh_tokens.revoke_family(record.family_id, now=now)
            # 必须在抛错前提交：会话依赖在异常时回滚，不提交等于没吊销。
            self._uow.commit()
            # 规则按消息里的 "token" 字样命中；实际只记录 user_id 与族 ID，不含任何令牌值。
            # nosemgrep: python.lang.security.audit.logging.logger-credential-leak.python-logger-credential-disclosure  # noqa: E501
            logger.warning(
                "auth.refresh_token_reused user_id=%s family=%s", record.user_id, record.family_id
            )
            raise RefreshTokenReusedError("刷新令牌已失效，请重新登录")

        if now >= record.expires_at:
            raise RefreshTokenInvalidError("刷新令牌已过期，请重新登录")

        account = self._credentials.find_by_id(record.user_id)
        if account is None:
            self._refresh_tokens.revoke_family(record.family_id, now=now)
            self._uow.commit()
            raise RefreshTokenInvalidError("账号不存在，请重新登录")
        if account.status != "ACTIVE":
            self._refresh_tokens.revoke_family(record.family_id, now=now)
            self._uow.commit()
            raise AccountDisabledError("账号已被停用，请联系管理员")

        new_token_id = uuid4()
        plaintext, token_hash = self._refresh_generator.generate()
        self._refresh_tokens.create(
            RefreshTokenRecord(
                token_id=new_token_id,
                user_id=account.user_id,
                token_hash=token_hash,
                family_id=record.family_id,
                expires_at=now + self._refresh_ttl,
                revoked_at=None,
                replaced_by_id=None,
                created_at=now,
            )
        )
        self._refresh_tokens.revoke(record.token_id, replaced_by_id=new_token_id, now=now)

        access: IssuedAccessToken = self._access_tokens.issue(
            user_id=account.user_id, platform_role=account.platform_role
        )
        self._uow.commit()
        return AuthSession(
            user=UserSummary.from_account(account),
            access_token=access.token,
            access_expires_in=access.expires_in,
            refresh_token=plaintext,
            refresh_expires_in=int(self._refresh_ttl.total_seconds()),
        )

    def logout(self, refresh_token: str) -> None:
        """幂等登出：无论令牌是否存在都返回成功，不泄露有效性。"""
        now = self._clock()
        record = self._refresh_tokens.find_by_hash(_hash_refresh_token(refresh_token))
        if record is not None:
            self._refresh_tokens.revoke_family(record.family_id, now=now)
            self._uow.commit()

    # ------------------------------------------------------------------
    # 自助改密
    # ------------------------------------------------------------------

    def change_password(
        self,
        *,
        user_id: UUID,
        current_password: str,
        new_password: str,
    ) -> None:
        account = self._require_account(user_id)
        if not account.password_hash or not self._hasher.verify(
            current_password, account.password_hash
        ):
            raise InvalidCredentialsError("当前密码不正确")
        validate_password(new_password, email=account.email)
        if self._hasher.verify(new_password, account.password_hash):
            raise PasswordUnchangedError("新密码不能与当前密码相同")

        now = self._clock()
        self._credentials.update_password_hash(user_id, self._hasher.hash(new_password), now=now)
        self._refresh_tokens.revoke_all_for_user(user_id, now=now)
        self._uow.commit()
        # 规则按消息里的 "password" 字样命中；事件名本身不含密码值，只记录 user_id。
        # nosemgrep: python.lang.security.audit.logging.logger-credential-leak.python-logger-credential-disclosure  # noqa: E501
        logger.info("auth.password_changed user_id=%s", user_id)

    # ------------------------------------------------------------------
    # 管理员账号管理
    # ------------------------------------------------------------------

    def list_users(
        self,
        *,
        status: str | None = None,
        cursor: str | None = None,
        limit: int = 20,
    ) -> Page[UserSummary]:
        normalized_limit = normalize_limit(limit)
        if status is not None and status not in _USER_STATUSES:
            raise ValidationFailedError(f"未知的账号状态：{status}")
        after_id = _decode_user_cursor(cursor)
        rows = self._credentials.list_accounts(
            status=status,
            after_id=after_id,
            limit=normalized_limit + 1,
        )
        if len(rows) <= normalized_limit:
            return Page(items=[UserSummary.from_account(row) for row in rows], next_cursor=None)
        visible = rows[:normalized_limit]
        return Page(
            items=[UserSummary.from_account(row) for row in visible],
            next_cursor=encode_cursor(str(visible[-1].user_id)),
        )

    def get_user(self, user_id: UUID) -> UserSummary:
        return UserSummary.from_account(self._require_account(user_id))

    def current_user(self, user_id: UUID) -> UserSummary:
        return self.get_user(user_id)

    def admin_create_user(
        self,
        *,
        email: str,
        password: str,
        display_name: str,
        platform_role: PlatformRole,
    ) -> UserSummary:
        normalized_email = normalize_email(email)
        clean_name = _clean_display_name(display_name)
        validate_password(password, email=normalized_email)
        if self._credentials.email_exists(normalized_email):
            raise EmailAlreadyRegisteredError("该邮箱已被注册")
        account = self._credentials.create_account(
            email=normalized_email,
            display_name=clean_name,
            password_hash=self._hasher.hash(password),
            platform_role=platform_role,
            now=self._clock(),
        )
        self._uow.commit()
        logger.info(
            "auth.admin_created_user user_id=%s role=%s", account.user_id, platform_role.value
        )
        return UserSummary.from_account(account)

    def admin_update_user(
        self,
        *,
        actor_id: UUID,
        user_id: UUID,
        display_name: str | None,
        platform_role: PlatformRole | None,
        status: str | None,
        expected_version: int,
    ) -> UserSummary:
        if status is not None and status not in _USER_STATUSES:
            raise ValidationFailedError(f"未知的账号状态：{status}")
        if user_id == actor_id and (
            status == "DISABLED"
            or (platform_role is not None and platform_role is not PlatformRole.ADMIN)
        ):
            raise ConflictError("不能停用或降权自己的管理员账号")

        target = self._require_account(user_id)
        loses_admin = account_is_admin(target) and (
            status == "DISABLED"
            or (platform_role is not None and platform_role is not PlatformRole.ADMIN)
        )
        if loses_admin and self._credentials.count_active_admins() <= 1:
            raise ConflictError("系统必须保留至少一个启用中的管理员")

        updated = self._credentials.update_account(
            user_id,
            display_name=_clean_display_name(display_name) if display_name is not None else None,
            platform_role=platform_role,
            status=status,
            expected_version=expected_version,
            now=self._clock(),
        )
        if result_is_demotion(target, updated):
            self._refresh_tokens.revoke_all_for_user(user_id, now=self._clock())
        self._uow.commit()
        logger.info("auth.admin_updated_user user_id=%s", user_id)
        return UserSummary.from_account(updated)

    def admin_reset_password(self, *, user_id: UUID, new_password: str) -> None:
        account = self._require_account(user_id)
        validate_password(new_password, email=account.email)
        now = self._clock()
        self._credentials.update_password_hash(user_id, self._hasher.hash(new_password), now=now)
        self._refresh_tokens.revoke_all_for_user(user_id, now=now)
        self._uow.commit()
        # 规则按消息里的 "password" 字样命中；只记录被重置账号的 user_id，不含密码值。
        # nosemgrep: python.lang.security.audit.logging.logger-credential-leak.python-logger-credential-disclosure  # noqa: E501
        logger.info("auth.admin_reset_password user_id=%s", user_id)

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------

    def _require_account(self, user_id: UUID) -> UserAccount:
        account = self._credentials.find_by_id(user_id)
        if account is None:
            raise NotFoundError("用户不存在")
        return account

    def _issue_session(self, account: UserAccount, *, now: datetime) -> AuthSession:
        access: IssuedAccessToken = self._access_tokens.issue(
            user_id=account.user_id, platform_role=account.platform_role
        )
        token_id = uuid4()
        plaintext, token_hash = self._refresh_generator.generate()
        self._refresh_tokens.create(
            RefreshTokenRecord(
                token_id=token_id,
                user_id=account.user_id,
                token_hash=token_hash,
                family_id=token_id,
                expires_at=now + self._refresh_ttl,
                revoked_at=None,
                replaced_by_id=None,
                created_at=now,
            )
        )
        return AuthSession(
            user=UserSummary.from_account(account),
            access_token=access.token,
            access_expires_in=access.expires_in,
            refresh_token=plaintext,
            refresh_expires_in=int(self._refresh_ttl.total_seconds()),
        )


def account_is_admin(account: UserAccount) -> bool:
    return account.platform_role is PlatformRole.ADMIN


def result_is_demotion(before: UserAccount, after: UserAccount) -> bool:
    """原本是启用中的管理员，更新后不再是 → 需要吊销其全部会话。"""
    was_active_admin = account_is_admin(before) and before.status == "ACTIVE"
    still_active_admin = account_is_admin(after) and after.status == "ACTIVE"
    return was_active_admin and not still_active_admin


def _clean_display_name(raw: str | None) -> str:
    value = (raw or "").strip()
    if not value:
        raise InvalidDisplayNameError("显示名称不能为空")
    if len(value) > _DISPLAY_NAME_MAX_LENGTH:
        raise InvalidDisplayNameError(f"显示名称不得超过 {_DISPLAY_NAME_MAX_LENGTH} 个字符")
    return value


def _hash_refresh_token(plaintext: str) -> str:
    # 令牌本身是 256 位随机串，sha256 足够；不需要慢哈希（避免每次刷新都付 CPU）。
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def _decode_user_cursor(cursor: str | None) -> UUID | None:
    raw = decode_cursor(cursor)
    if raw is None:
        return None
    try:
        return UUID(raw)
    except ValueError as exc:
        raise ValidationFailedError("cursor 非法") from exc


__all__ = [
    "AuthService",
    "AuthSession",
    "REFRESH_TOKEN_TTL",
    "RegistrationConfig",
]
