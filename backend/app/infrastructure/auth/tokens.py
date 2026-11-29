"""访问令牌签发与刷新令牌生成。

- 访问令牌：HS256 JWT，声明集合与 ``jwt.py`` 的校验策略**一一对应**
  （``sub`` / ``platform_role`` / ``iss`` / ``aud`` / ``iat`` / ``nbf`` / ``exp``）。
  签发与校验分处两个模块，任何一侧改声明都必须同步改另一侧与测试。
- 刷新令牌：256 位随机串（``secrets.token_urlsafe(32)``），库里只存 SHA-256 摘要。
  它不是 JWT——刷新令牌不需要自包含声明，硬塞进 JWT 只会多一份需要校验的攻击面。
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt

from app.application.identity.ports import IssuedAccessToken
from app.domain.identity.models import PlatformRole

_ALGORITHM = "HS256"
_REFRESH_TOKEN_BYTES = 32


class Hs256AccessTokenIssuer:
    def __init__(
        self,
        *,
        secret: str,
        issuer: str,
        audience: str,
        expire_minutes: int,
    ) -> None:
        if not secret:
            raise ValueError("JWT 密钥未配置")
        if expire_minutes <= 0:
            raise ValueError("访问令牌有效期必须为正")
        self._secret = secret
        self._issuer = issuer
        self._audience = audience
        self._expire_minutes = expire_minutes

    def issue(self, *, user_id: UUID, platform_role: PlatformRole) -> IssuedAccessToken:
        now = datetime.now(UTC)
        expires_at = now + timedelta(minutes=self._expire_minutes)
        payload = {
            "sub": str(user_id),
            "platform_role": platform_role.value,
            "iss": self._issuer,
            "aud": self._audience,
            "iat": int(now.timestamp()),
            "nbf": int(now.timestamp()),
            "exp": int(expires_at.timestamp()),
            "jti": uuid4().hex,
        }
        token = jwt.encode(payload, self._secret, algorithm=_ALGORITHM)
        if isinstance(token, bytes):  # PyJWT 1.x 兼容分支；2.x 直接返回 str
            token = token.decode("ascii")
        return IssuedAccessToken(token=token, expires_in=self._expire_minutes * 60)


class SecureRefreshTokenGenerator:
    """生成 ``(明文, sha256 摘要)``；明文只回客户端，摘要入库。"""

    def generate(self) -> tuple[str, str]:
        plaintext = secrets.token_urlsafe(_REFRESH_TOKEN_BYTES)
        return plaintext, hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


__all__ = ["Hs256AccessTokenIssuer", "SecureRefreshTokenGenerator"]
