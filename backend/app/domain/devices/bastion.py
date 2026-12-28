"""跳板机设备档案的安全字段校验。"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Mapping

from app.domain.devices.errors import DomainValidationError

_HOSTNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,253}[A-Za-z0-9]$")
_SECRET_KEYS = frozenset({"password", "passwd", "private_key", "privateKey", "token", "secret"})
_ALLOWED_KEYS = frozenset({"host", "port", "protocol", "credential_ref", "network_zone", "purpose"})


def validate_bastion_capability(value: Mapping[str, object]) -> None:
    """校验跳板机连接拓扑，拒绝凭据和任意命令字段。"""

    bastion = value.get("bastion")
    if not isinstance(bastion, Mapping):
        raise DomainValidationError("跳板机必须提供 capability_profile.bastion 对象")
    if _SECRET_KEYS.intersection(bastion):
        raise DomainValidationError("跳板机档案不得保存密码、私钥、Token 或 Secret")
    if set(bastion) - _ALLOWED_KEYS:
        raise DomainValidationError("跳板机档案包含未允许的连接字段")
    required = {"host", "port", "protocol", "credential_ref"}
    if not required.issubset(bastion):
        raise DomainValidationError("跳板机必须填写 host、port、protocol、credential_ref")

    host = bastion["host"]
    if not isinstance(host, str) or not host.strip() or any(char.isspace() for char in host):
        raise DomainValidationError("跳板机 host 必须是非空主机名或 IP 地址")
    host = host.strip()
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not _HOSTNAME_RE.fullmatch(host) or ".." in host:
            raise DomainValidationError("跳板机 host 格式非法") from None

    port = bastion["port"]
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise DomainValidationError("跳板机 port 必须是 1 到 65535 的整数")
    if bastion["protocol"] != "SSH":
        raise DomainValidationError("跳板机 protocol 当前只允许 SSH")
    credential_ref = bastion["credential_ref"]
    if (
        not isinstance(credential_ref, str)
        or not credential_ref.strip()
        or len(credential_ref) > 200
    ):
        raise DomainValidationError("跳板机 credential_ref 必须是凭据系统引用")


__all__ = ["validate_bastion_capability"]
