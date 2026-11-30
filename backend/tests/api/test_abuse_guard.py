"""反爬与防泄露中间件测试（V61-SEC）。

三条不变量：
1. 敏感路径一律 404（不是 403——403 等于确认文件存在）；
2. 匿名爬虫 UA 被 403，而**已认证**请求与正常浏览器不受影响；
3. 超大请求体 413，非法 Content-Length 400。
"""

from __future__ import annotations

import pytest
from app import main as main_module
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

_BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _client(monkeypatch: pytest.MonkeyPatch, **overrides: object) -> TestClient:
    settings = Settings(env="local", **overrides)
    monkeypatch.setattr(main_module, "get_settings", lambda: settings)
    return TestClient(create_app())


@pytest.mark.parametrize(
    "path",
    [
        "/.env",
        "/.env.production",
        "/.git/config",
        "/backup/db.sql",
        "/dump.sql",
        "/wp-login.php",
        "/docker-compose.yml",
        "/private.pem",
    ],
)
def test_sensitive_paths_return_404_not_403(monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    response = _client(monkeypatch).get(path)
    # 404 而不是 403：403 会告诉攻击者"这里确实有文件，只是被拒"。
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    "user_agent",
    ["sqlmap/1.8", "zgrab/0.2", "nikto/2.5", "nuclei/3.1", "masscan/1.3"],
)
def test_anonymous_bot_user_agents_are_blocked(
    monkeypatch: pytest.MonkeyPatch, user_agent: str
) -> None:
    response = _client(monkeypatch).get("/api/v1/platform/meta", headers={"User-Agent": user_agent})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_empty_user_agent_is_treated_as_script(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch).get("/api/v1/platform/meta", headers={"User-Agent": ""})
    assert response.status_code == 403


def test_normal_browser_is_not_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch).get(
        "/api/v1/platform/meta", headers={"User-Agent": _BROWSER_UA}
    )
    assert response.status_code == 200


def test_authenticated_requests_bypass_bot_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """内部 CLI/自动化工具可能用任意 UA；只要带了凭据就不做 UA 拦截。"""
    response = _client(monkeypatch).get(
        "/api/v1/me",
        headers={"User-Agent": "python-requests/2.32", "Authorization": "Bearer invalid"},
    )
    # 不是 403（被反爬拦截），而是 401（凭据无效）——说明请求进到了认证层。
    assert response.status_code == 401


def test_health_and_metrics_are_exempt(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    assert client.get("/health", headers={"User-Agent": "sqlmap/1.8"}).status_code == 200


@pytest.mark.parametrize(
    "user_agent",
    ["curl/8.7.1", "python-httpx/0.28.1", "python-requests/2.32", "go-http-client/2.0"],
)
def test_ops_tooling_user_agents_are_not_blocked(
    monkeypatch: pytest.MonkeyPatch, user_agent: str
) -> None:
    """运维脚本 / CI 冒烟 / 内部工具的正常 UA 不得被拦。

    实测教训：把这些 UA 列入黑名单会直接打挂 `scripts/ops/*_drill.py` 与
    `readonly_endpoint_smoke`——安全设施不能以打断部署验证为代价。
    """
    response = _client(monkeypatch).get("/api/v1/platform/meta", headers={"User-Agent": user_agent})
    assert response.status_code == 200


def test_body_size_limit_returns_413(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, abuse_guard_max_body_bytes=16)
    response = client.post(
        "/api/v1/auth/login",
        content=b"x" * 64,
        headers={"Content-Type": "application/json", "User-Agent": _BROWSER_UA},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_invalid_content_length_returns_400(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    response = client.post(
        "/api/v1/auth/login",
        content=b"{}",
        headers={
            "Content-Type": "application/json",
            "User-Agent": _BROWSER_UA,
            "Content-Length": "not-a-number",
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_failed"


def test_guard_can_be_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, abuse_guard_enabled=False)
    assert client.get("/.env").status_code == 404  # 路由本身不存在
    assert (
        client.get("/api/v1/platform/meta", headers={"User-Agent": "curl/8.7.1"}).status_code == 200
    )
