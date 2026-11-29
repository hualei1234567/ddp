"""身份用例所需的仓储 / 服务端口（由 infrastructure 实现）。

分层约束：本模块只声明 ``Protocol`` 与不可变数据类，不 import SQLAlchemy、
FastAPI 或任何哈希库；时钟由调用方传入 ``now``，便于测试固定时间。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.identity.credentials import LoginThrottle
from app.domain.identity.models import PlatformRole, ProjectRole


class ProjectRepository(Protocol):
    def exists(self, project_id: UUID) -> bool:
        """仅判断项目是否存在，不返回可用于越权的详细信息。"""


class ProjectMembershipRepository(Protocol):
    def role_for(self, project_id: UUID, user_id: UUID) -> ProjectRole | None:
        """查询用户在指定项目中的角色；无成员资格返回 ``None``。"""


# --------------------------------------------------------------------------
# 账号与凭据
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UserAccount:
    """账号的完整内部视图；**不得**直接序列化给客户端（含密码哈希）。"""

    user_id: UUID
    display_name: str
    platform_role: PlatformRole
    status: str
    email: str | None
    password_hash: str | None
    failed_login_attempts: int
    locked_until: datetime | None
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int

    @property
    def throttle(self) -> LoginThrottle:
        return LoginThrottle(
            failed_attempts=self.failed_login_attempts,
            locked_until=self.locked_until,
        )

    @property
    def can_password_login(self) -> bool:
        """历史用户（issue_jwt 脚本创建）没有邮箱与密码，不能走密码登录。"""
        return bool(self.email) and bool(self.password_hash)


@dataclass(frozen=True, slots=True)
class UserSummary:
    """可安全回显给客户端的账号摘要。"""

    user_id: UUID
    display_name: str
    platform_role: PlatformRole
    status: str
    email: str | None
    last_login_at: datetime | None
    created_at: datetime
    version: int

    @classmethod
    def from_account(cls, account: UserAccount) -> UserSummary:
        return cls(
            user_id=account.user_id,
            display_name=account.display_name,
            platform_role=account.platform_role,
            status=account.status,
            email=account.email,
            last_login_at=account.last_login_at,
            created_at=account.created_at,
            version=account.version,
        )


class CredentialRepository(Protocol):
    def find_by_email(self, email: str) -> UserAccount | None: ...

    def find_by_id(self, user_id: UUID) -> UserAccount | None: ...

    def email_exists(self, email: str) -> bool: ...

    def has_password_account(self) -> bool:
        """是否已有任一具备密码凭据的账号；用于首次注册的引导管理员判定。

        用存在性判定（``SELECT 1 ... LIMIT 1``）而不是 ``COUNT``：
        登录页每次加载都会查一次，全表计数没有必要。
        """

    def create_account(
        self,
        *,
        email: str,
        display_name: str,
        password_hash: str,
        platform_role: PlatformRole,
        now: datetime,
    ) -> UserAccount: ...

    def update_password_hash(self, user_id: UUID, password_hash: str, *, now: datetime) -> None: ...

    def record_login_success(self, user_id: UUID, *, now: datetime) -> None: ...

    def record_login_failure(
        self,
        user_id: UUID,
        throttle: LoginThrottle,
        *,
        now: datetime,
    ) -> None: ...

    def update_account(
        self,
        user_id: UUID,
        *,
        display_name: str | None,
        platform_role: PlatformRole | None,
        status: str | None,
        expected_version: int,
        now: datetime,
    ) -> UserAccount:
        """管理员修改账号；``expected_version`` 不匹配时抛冲突。"""

    def list_accounts(
        self,
        *,
        status: str | None,
        after_id: UUID | None,
        limit: int,
    ) -> list[UserAccount]:
        """按 ``user_id`` 升序键集分页；``limit`` 由调用方多取一条判断有无下一页。"""

    def count_active_admins(self) -> int:
        """启用中的平台管理员数量；用于"必须保留至少一个管理员"的兜底。"""


# --------------------------------------------------------------------------
# 刷新令牌（轮换 + 复用检测）
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RefreshTokenRecord:
    token_id: UUID
    user_id: UUID
    token_hash: str
    family_id: UUID
    expires_at: datetime
    revoked_at: datetime | None
    replaced_by_id: UUID | None
    created_at: datetime


class RefreshTokenRepository(Protocol):
    def create(self, record: RefreshTokenRecord) -> None: ...

    def find_by_hash(self, token_hash: str) -> RefreshTokenRecord | None: ...

    def revoke(
        self,
        token_id: UUID,
        *,
        replaced_by_id: UUID | None,
        now: datetime,
    ) -> None: ...

    def revoke_family(self, family_id: UUID, *, now: datetime) -> None: ...

    def revoke_all_for_user(self, user_id: UUID, *, now: datetime) -> None: ...


# --------------------------------------------------------------------------
# 密码哈希 / 令牌签发
# --------------------------------------------------------------------------


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password: str, encoded: str) -> bool: ...

    def needs_rehash(self, encoded: str) -> bool:
        """参数已过时（例如提高过成本因子）时返回 True，登录成功后就地升级。"""


@dataclass(frozen=True, slots=True)
class IssuedAccessToken:
    token: str
    expires_in: int


class AccessTokenIssuer(Protocol):
    def issue(self, *, user_id: UUID, platform_role: PlatformRole) -> IssuedAccessToken: ...


class UnitOfWork(Protocol):
    """事务边界：写用例成功后由应用层显式提交（会话依赖不自动提交）。"""

    def commit(self) -> None: ...


class RefreshTokenGenerator(Protocol):
    def generate(self) -> tuple[str, str]:
        """返回 ``(明文令牌, 令牌哈希)``；明文只回给客户端，库里只存哈希。"""
