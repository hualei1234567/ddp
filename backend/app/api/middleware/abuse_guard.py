"""反爬与滥用防护中间件（V61-SEC）。

三层防护，彼此独立、都可单独关闭：

1. **机器人识别**：``User-Agent`` 命中已知爬虫/扫描器特征时，对**匿名**请求
   直接 403。为什么不看 IP：公网经 Cloudflare 隧道时所有用户共享同一来源
   IP，按 IP 封禁会误伤全站；UA 是可伪造的弱信号，但作为**成本极低的
   第一道过滤**仍然有效（真正的防线是认证闸门 + 限流）。
2. **敏感路径防护**：``/.env``、``/.git/``、``/backup``、``*.sql`` 等常见
   泄露探针**一律 404**（不是 403——403 等于确认"这里确实有东西"）。
3. **请求体上限**：``Content-Length`` 超过配置上限直接 413，避免超大请求
   把内存/带宽打满（上传走预签名直传，不经过本中间件）。

设计边界（必须诚实）：
- 本中间件**不是** WAF，不做规则引擎与 IP 信誉库；
- 已认证用户的 UA 不参与拦截（内部 CLI/自动化工具可能用任意 UA）；
- 所有拒绝都记结构化日志（含脱敏后的 UA 摘要），便于告警与取证。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from app.core.config import Settings

logger = logging.getLogger("ddp.abuse_guard")

#: 已知**漏洞扫描器**的 UA 特征（小写子串匹配）。
#:
#: 刻意**不**包含 `curl/` / `httpx/` / `python-requests/` / `go-http-client/`：
#: 这些是运维脚本、CI 冒烟与内部工具的正常客户端，拦掉它们会打断部署验证
#: 与巡检（实测会直接打挂 `scripts/ops/*_drill.py` 与 `readonly_endpoint_smoke`）。
#: UA 可伪造，本列表只是**降低噪声**，真正的边界是认证 + 限流 + 账号锁定。
_BLOCKED_USER_AGENTS: tuple[str, ...] = (
    "sqlmap",
    "nikto",
    "nmap",
    "masscan",
    "zgrab",
    "nuclei",
    "dirbuster",
    "gobuster",
    "ffuf",
    "wpscan",
    "acunetix",
    "netsparker",
    "burpsuite",
    "openvas",
    "nessus",
)

#: 常见泄露探针路径（正则，整段匹配）。
#:
#: 命中即 404（而不是 403）：403 会告诉攻击者"这个文件存在，只是被拒"。
_SENSITIVE_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^/\.env(\..*)?$", re.IGNORECASE),
    re.compile(r"^/\.git(/.*)?$", re.IGNORECASE),
    re.compile(r"^/\.svn(/.*)?$", re.IGNORECASE),
    re.compile(r"^/\.ds_store$", re.IGNORECASE),
    re.compile(r"^/(backup|backups|dump|dumps|db|database)(/.*)?$", re.IGNORECASE),
    re.compile(r".*\.(sql|sqlite|sqlite3|bak|old|swp|pem|key|p12|pfx)$", re.IGNORECASE),
    # WordPress / phpMyAdmin 等常见探针：同时覆盖目录形态与 .php 文件形态。
    re.compile(
        r"^/(wp-admin|wp-login|wp-content|phpmyadmin|adminer|\.aws|\.ssh)(/.*|\.php)?$",
        re.IGNORECASE,
    ),
    re.compile(r"^/(docker-compose\.ya?ml|Dockerfile|Makefile|\.dockerignore)$", re.IGNORECASE),
)

#: 不需要机器人拦截的路径前缀（健康检查、指标抓取由各自机制鉴权）。
_BOT_GUARD_EXEMPT_PREFIXES = ("/health", "/metrics", "/api/v1/health")


@dataclass(frozen=True, slots=True)
class _Rejection:
    status_code: int
    code: str
    message: str
    reason: str


class AbuseGuardMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        super().__init__(app)
        self._settings = settings

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if not self._settings.abuse_guard_enabled:
            return await call_next(request)

        path = request.url.path

        # 1) 敏感路径：一律 404，不确认文件是否存在。
        if self._settings.abuse_guard_block_sensitive_paths and _is_sensitive_path(path):
            return self._reject(
                request,
                _Rejection(
                    status_code=404,
                    code="not_found",
                    message="资源不存在",
                    reason="sensitive_path",
                ),
            )

        # 2) 请求体上限（只对声明了 Content-Length 的请求；分块传输由服务器层兜底）。
        limit = self._settings.abuse_guard_max_body_bytes
        if limit > 0:
            raw_length = request.headers.get("content-length")
            if raw_length is not None:
                try:
                    declared = int(raw_length)
                except ValueError:
                    return self._reject(
                        request,
                        _Rejection(
                            status_code=400,
                            code="validation_failed",
                            message="Content-Length 非法",
                            reason="invalid_content_length",
                        ),
                    )
                if declared > limit:
                    return self._reject(
                        request,
                        _Rejection(
                            status_code=413,
                            code="file_too_large",
                            message=f"请求体超过上限（{limit} 字节）",
                            reason="body_too_large",
                        ),
                    )

        # 3) 机器人识别：只拦匿名请求（已认证用户不参与，避免误伤自动化工具）。
        if (
            self._settings.abuse_guard_block_bots
            and not _is_exempt_from_bot_guard(path)
            and _looks_like_bot(request)
            and not _has_credentials(request)
        ):
            return self._reject(
                request,
                _Rejection(
                    status_code=403,
                    code="forbidden",
                    message="该客户端不允许访问",
                    reason="bot_user_agent",
                ),
            )

        return await call_next(request)

    def _reject(self, request: Request, rejection: _Rejection) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.warning(
            "反爬/滥用拦截 path=%s reason=%s ua=%r",
            request.url.path,
            rejection.reason,
            _ua_fingerprint(request.headers.get("user-agent")),
        )
        return JSONResponse(
            status_code=rejection.status_code,
            content={
                "error": {
                    "code": rejection.code,
                    "message": rejection.message,
                    "request_id": request_id,
                }
            },
        )


def _is_sensitive_path(path: str) -> bool:
    return any(pattern.match(path) for pattern in _SENSITIVE_PATH_PATTERNS)


def _is_exempt_from_bot_guard(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in _BOT_GUARD_EXEMPT_PREFIXES)


def _has_credentials(request: Request) -> bool:
    """是否携带了任何认证材料；有则不参与机器人拦截。"""
    if request.headers.get("authorization"):
        return True
    # 本地 Header 认证（仅 local + loopback）也算已认证。
    return bool(request.headers.get("x-user-id"))


def _looks_like_bot(request: Request) -> bool:
    ua = (request.headers.get("user-agent") or "").strip().lower()
    if not ua:
        # 空 UA 是脚本的典型特征；但部分健康检查也不带 UA，
        # 因此只在非豁免路径上拦截（调用方已排除 /health）。
        return True
    return any(token in ua for token in _BLOCKED_USER_AGENTS)


def _ua_fingerprint(user_agent: str | None) -> str:
    """只记录 UA 的前 64 个字符：足够定位客户端类型，又不落全量指纹。"""
    if not user_agent:
        return "<empty>"
    return user_agent[:64]


__all__ = ["AbuseGuardMiddleware"]
