"""认证路由的依赖组装。

哈希器与命中诱饵哈希都是**进程级单例**：scrypt 单次派生约数十毫秒，
若按请求构造会平白拖慢登录接口并放大 CPU 消耗。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from app.api.deps import DbSession
from app.application.identity.auth_service import AuthService
from app.core.config import Settings, get_settings
from app.infrastructure.auth.password import ScryptPasswordHasher
from app.infrastructure.auth.tokens import (
    Hs256AccessTokenIssuer,
    SecureRefreshTokenGenerator,
)
from app.infrastructure.repositories.auth import (
    SqlCredentialRepository,
    SqlRefreshTokenRepository,
    SqlUnitOfWork,
)

_DUMMY_PASSWORD = "ddp-timing-equalizer-placeholder"  # noqa: S105 - 诱饵哈希的输入，不是凭据


@lru_cache(maxsize=1)
def get_password_hasher() -> ScryptPasswordHasher:
    return ScryptPasswordHasher()


@lru_cache(maxsize=1)
def get_dummy_password_hash() -> str:
    return get_password_hasher().hash(_DUMMY_PASSWORD)


def get_auth_service(
    session: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
    # 通过 Depends 注入而不是直接调用：测试可以覆盖为低成本的 scrypt 参数，
    # 否则每个登录用例都要付生产成本（单次派生数十毫秒）。
    hasher: Annotated[ScryptPasswordHasher, Depends(get_password_hasher)],
    dummy_hash: Annotated[str, Depends(get_dummy_password_hash)],
) -> AuthService:
    return AuthService(
        credentials=SqlCredentialRepository(session),
        refresh_tokens=SqlRefreshTokenRepository(session),
        hasher=hasher,
        access_tokens=Hs256AccessTokenIssuer(
            secret=settings.jwt_secret,
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            expire_minutes=settings.jwt_expire_minutes,
        ),
        refresh_generator=SecureRefreshTokenGenerator(),
        uow=SqlUnitOfWork(session),
        registration_enabled=settings.auth_allow_registration,
        bootstrap_token=settings.auth_bootstrap_token or None,
        dummy_password_hash=dummy_hash,
    )


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]

__all__ = ["AuthServiceDep", "get_auth_service", "get_password_hasher"]
