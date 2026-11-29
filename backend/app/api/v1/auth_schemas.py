"""认证与账号管理 HTTP 模型（严格模式：未知字段拒绝）。"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.application.identity.auth_service import AuthSession, RegistrationConfig
from app.application.identity.ports import UserSummary
from app.domain.identity.models import PlatformRole

# 密码长度由领域层裁决（中文错误信息更准确），这里只挡住明显异常的巨型载荷。
_PASSWORD_MAX = 128
_REFRESH_TOKEN_MAX = 512


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterIn(_StrictModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=_PASSWORD_MAX)
    display_name: str = Field(min_length=1, max_length=200)
    bootstrap_token: str | None = Field(default=None, max_length=256)


class LoginIn(_StrictModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=_PASSWORD_MAX)


class RefreshIn(_StrictModel):
    refresh_token: str = Field(min_length=1, max_length=_REFRESH_TOKEN_MAX)


class LogoutIn(_StrictModel):
    refresh_token: str = Field(min_length=1, max_length=_REFRESH_TOKEN_MAX)


class ChangePasswordIn(_StrictModel):
    current_password: str = Field(min_length=1, max_length=_PASSWORD_MAX)
    new_password: str = Field(min_length=1, max_length=_PASSWORD_MAX)


class UserOut(BaseModel):
    user_id: UUID
    display_name: str
    email: str | None
    platform_role: PlatformRole
    status: str
    last_login_at: datetime | None
    created_at: datetime
    version: int

    @classmethod
    def from_domain(cls, user: UserSummary) -> UserOut:
        return cls(
            user_id=user.user_id,
            display_name=user.display_name,
            email=user.email,
            platform_role=user.platform_role,
            status=user.status,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
            version=user.version,
        )


class AuthSessionOut(BaseModel):
    access_token: str
    token_type: str = "Bearer"  # noqa: S105 - 协议字段名，不是凭据
    expires_in: int
    refresh_token: str
    refresh_expires_in: int
    user: UserOut

    @classmethod
    def from_domain(cls, session: AuthSession) -> AuthSessionOut:
        return cls(
            access_token=session.access_token,
            expires_in=session.access_expires_in,
            refresh_token=session.refresh_token,
            refresh_expires_in=session.refresh_expires_in,
            user=UserOut.from_domain(session.user),
        )


class AuthConfigOut(BaseModel):
    registration_open: bool
    bootstrap_required: bool
    bootstrap_token_required: bool

    @classmethod
    def from_domain(cls, config: RegistrationConfig) -> AuthConfigOut:
        return cls(
            registration_open=config.registration_open,
            bootstrap_required=config.bootstrap_required,
            bootstrap_token_required=config.bootstrap_token_required,
        )


class UserCreateIn(_StrictModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=_PASSWORD_MAX)
    display_name: str = Field(min_length=1, max_length=200)
    platform_role: PlatformRole = PlatformRole.MEMBER


class UserPatchIn(_StrictModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    platform_role: PlatformRole | None = None
    status: str | None = Field(default=None, pattern="^(ACTIVE|DISABLED)$")


class PasswordResetIn(_StrictModel):
    new_password: str = Field(min_length=1, max_length=_PASSWORD_MAX)


__all__ = [
    "AuthConfigOut",
    "AuthSessionOut",
    "ChangePasswordIn",
    "LoginIn",
    "LogoutIn",
    "PasswordResetIn",
    "RefreshIn",
    "RegisterIn",
    "UserCreateIn",
    "UserOut",
    "UserPatchIn",
]
