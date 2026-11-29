"""密码哈希适配器：``hashlib.scrypt``（RFC 7914），零新增依赖。

为什么用 scrypt 而不是 Argon2id
------------------------------
CLAUDE.md《复用优先与代码质量标准》要求协议/加密类能力用成熟实现，不得自研。
``hashlib.scrypt`` 是 CPython 对 OpenSSL scrypt 的**标准库封装**——不是自研算法，
且 OWASP《Password Storage Cheat Sheet》把 scrypt 列为可接受方案（参数
N=2^15, r=8, p=3 即其推荐档）。引入 ``argon2-cffi`` 会新增一个编译型依赖，
需要额外的供应链与构建镜像评审；在当前规模下收益不足以抵消该成本。
决策记录：``docs/adr/0052-scrypt-password-hashing.md``。

存储格式
--------
``scrypt$<n>$<r>$<p>$<salt_b64>$<hash_b64>``

- 明文密码永不落库、不落日志；盐每次随机 16 字节；
- 校验用 ``hmac.compare_digest`` 常量时间比较；
- 解析时对参数设上限，避免被篡改的哈希串（如 N=2^30）拖垮进程。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
from dataclasses import dataclass

_ALGORITHM = "scrypt"
_SALT_BYTES = 16
_KEY_BYTES = 32

# OWASP 推荐档：N=2^15, r=8, p=3（约 32 MiB 内存、数十毫秒）。
_DEFAULT_N = 2**15
_DEFAULT_R = 8
_DEFAULT_P = 3
# hashlib.scrypt 默认 maxmem 恰为 32 MiB，本档位所需内存略高于该值，必须显式放宽。
_MAXMEM = 64 * 1024 * 1024

# 解析上限：被篡改的哈希串不得让服务器做超大计算。
_MAX_N = 2**20
_MAX_R = 32
_MAX_P = 16
_MAX_ENCODED_LENGTH = 512


@dataclass(frozen=True, slots=True)
class ScryptParams:
    n: int = _DEFAULT_N
    r: int = _DEFAULT_R
    p: int = _DEFAULT_P


class ScryptPasswordHasher:
    """``PasswordHasher`` 端口的 scrypt 实现。"""

    def __init__(self, params: ScryptParams | None = None) -> None:
        self._params = params or ScryptParams()

    def hash(self, password: str) -> str:
        if not isinstance(password, str) or not password:
            raise ValueError("密码不能为空")
        salt = secrets.token_bytes(_SALT_BYTES)
        digest = self._derive(password, salt, self._params)
        return "$".join(
            (
                _ALGORITHM,
                str(self._params.n),
                str(self._params.r),
                str(self._params.p),
                _b64encode(salt),
                _b64encode(digest),
            )
        )

    def verify(self, password: str, encoded: str) -> bool:
        parsed = _parse(encoded)
        if parsed is None or not isinstance(password, str) or not password:
            return False
        params, salt, expected = parsed
        try:
            actual = self._derive(password, salt, params)
        except (ValueError, MemoryError):
            return False
        return hmac.compare_digest(actual, expected)

    def needs_rehash(self, encoded: str) -> bool:
        parsed = _parse(encoded)
        if parsed is None:
            return True
        params, _, _ = parsed
        return params.n < self._params.n or params.r < self._params.r or params.p < self._params.p

    @staticmethod
    def _derive(password: str, salt: bytes, params: ScryptParams) -> bytes:
        return hashlib.scrypt(  # type: ignore[attr-defined]
            password.encode("utf-8"),
            salt=salt,
            n=params.n,
            r=params.r,
            p=params.p,
            dklen=_KEY_BYTES,
            maxmem=_MAXMEM,
        )


def _parse(encoded: str) -> tuple[ScryptParams, bytes, bytes] | None:
    if not isinstance(encoded, str) or len(encoded) > _MAX_ENCODED_LENGTH:
        return None
    parts = encoded.split("$")
    if len(parts) != 6 or parts[0] != _ALGORITHM:
        return None
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = _b64decode(parts[4])
        digest = _b64decode(parts[5])
    except (ValueError, binascii.Error):
        return None
    if not (2 <= n <= _MAX_N and 1 <= r <= _MAX_R and 1 <= p <= _MAX_P):
        return None
    if len(salt) < _SALT_BYTES or len(digest) != _KEY_BYTES:
        return None
    return ScryptParams(n=n, r=r, p=p), salt, digest


def _b64encode(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.b64decode(value.encode("ascii"), validate=True)


__all__ = ["ScryptParams", "ScryptPasswordHasher"]
