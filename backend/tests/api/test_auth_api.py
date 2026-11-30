"""认证与账号管理 API 集成测试。

真实 SQLite + 真实仓储 + 真实 HS256 签发/校验，只有密码哈希成本被调到
最低档（``2**10``）——生产参数另有单测覆盖，这里关注的是行为而非耗时。
"""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import pytest
from app.api.deps import get_current_principal
from app.api.v1.auth_dependencies import get_dummy_password_hash, get_password_hasher
from app.core.config import Settings, get_settings
from app.domain.identity.models import Principal
from app.infrastructure.auth.password import ScryptParams, ScryptPasswordHasher
from app.infrastructure.db.base import Base
from app.infrastructure.db.session import (
    create_db_engine,
    create_session_factory,
    get_session,
)
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from tests.jwt_support import JWT_AUDIENCE, JWT_ISSUER, JWT_SECRET
from tests.support_clients import managed_client

_FAST_HASHER = ScryptPasswordHasher(ScryptParams(n=2**10, r=8, p=1))
_BASE_SETTINGS = Settings(
    env="test",
    jwt_secret=JWT_SECRET,
    jwt_issuer=JWT_ISSUER,
    jwt_audience=JWT_AUDIENCE,
    auth_allow_registration=False,
    # 显式清空：宿主机 .env 里可能配置了引导令牌（生产部署需要），
    # 测试必须与宿主环境隔离，否则"首次初始化"用例会被意外要求令牌。
    auth_bootstrap_token="",
)
_STRONG_PASSWORD = "正确的长密码-2026"


@pytest.fixture()
def auth_db() -> Iterator[sessionmaker[Session]]:
    engine = create_db_engine(
        "sqlite+pysqlite:///:memory:",
        pool_size=1,
        max_overflow=0,
        pool_timeout_seconds=5,
        connect_timeout_seconds=5,
    )
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    try:
        yield factory
    finally:
        engine.dispose()


def _client(
    factory: sessionmaker[Session],
    *,
    settings: Settings | None = None,
    principal: Principal | None = None,
) -> TestClient:
    app = create_app()

    def override_session() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: settings or _BASE_SETTINGS
    app.dependency_overrides[get_password_hasher] = lambda: _FAST_HASHER
    app.dependency_overrides[get_dummy_password_hash] = lambda: _FAST_HASHER.hash("dummy")
    if principal is not None:
        app.dependency_overrides[get_current_principal] = lambda: principal
    return managed_client(app)


def _register_bootstrap(client: TestClient, email: str = "admin@ddp.local") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": _STRONG_PASSWORD,
            "display_name": "引导管理员",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_config_reports_bootstrap_when_no_accounts(
    auth_db: sessionmaker[Session],
) -> None:
    body = _client(auth_db).get("/api/v1/auth/config").json()
    assert body == {
        "registration_open": True,
        "bootstrap_required": True,
        "bootstrap_token_required": False,
    }


def test_bootstrap_registration_creates_admin_and_tokens(
    auth_db: sessionmaker[Session],
) -> None:
    body = _register_bootstrap(_client(auth_db))

    assert body["token_type"] == "Bearer"
    assert body["access_token"]
    assert body["refresh_token"]
    assert body["expires_in"] > 0
    assert body["refresh_expires_in"] > body["expires_in"]
    assert body["user"]["platform_role"] == "admin"
    assert body["user"]["email"] == "admin@ddp.local"
    assert body["user"]["status"] == "ACTIVE"


def test_registration_closes_after_bootstrap(auth_db: sessionmaker[Session]) -> None:
    client = _client(auth_db)
    _register_bootstrap(client)

    config = client.get("/api/v1/auth/config").json()
    assert config["registration_open"] is False
    assert config["bootstrap_required"] is False

    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "second@ddp.local",
            "password": _STRONG_PASSWORD,
            "display_name": "第二个人",
        },
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_login_token_authenticates_real_request(
    auth_db: sessionmaker[Session],
) -> None:
    client = _client(auth_db)
    _register_bootstrap(client)

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "ADMIN@ddp.local", "password": _STRONG_PASSWORD},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]

    me = client.get("/api/v1/me", headers=_bearer(token))
    assert me.status_code == 200, me.text
    body = me.json()
    assert body["email"] == "admin@ddp.local"
    assert body["status"] == "ACTIVE"
    assert body["version"] == 1
    assert body["last_login_at"] is not None  # 登录成功必须刷新最近登录时间


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "admin@ddp.local", "password": "wrong-password-2026"},
        {"email": "nobody@ddp.local", "password": _STRONG_PASSWORD},
    ],
)
def test_bad_credentials_are_indistinguishable(
    auth_db: sessionmaker[Session], payload: dict[str, str]
) -> None:
    client = _client(auth_db)
    _register_bootstrap(client)

    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 401
    # 两种情况必须给出完全一致的错误体，避免账号枚举。
    assert response.json()["error"]["code"] == "invalid_credentials"
    assert response.json()["error"]["message"] == "邮箱或密码错误"


def test_repeated_failures_lock_account(auth_db: sessionmaker[Session]) -> None:
    client = _client(auth_db)
    _register_bootstrap(client)

    for _ in range(5):
        failed = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@ddp.local", "password": "wrong-password-2026"},
        )
        assert failed.status_code == 401

    locked = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ddp.local", "password": _STRONG_PASSWORD},
    )
    assert locked.status_code == 423
    assert locked.json()["error"]["code"] == "account_locked"


def test_refresh_rotates_and_detects_reuse(auth_db: sessionmaker[Session]) -> None:
    client = _client(auth_db)
    first = _register_bootstrap(client)
    original_refresh = first["refresh_token"]

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": original_refresh})
    assert rotated.status_code == 200, rotated.text
    new_refresh = rotated.json()["refresh_token"]
    assert new_refresh != original_refresh

    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": original_refresh})
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "refresh_token_reused"

    # 复用检测会吊销整族：刚轮换出来的新令牌也随之一并失效。
    after_family_revoked = client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
    assert after_family_revoked.status_code == 401


def test_logout_revokes_refresh_token(auth_db: sessionmaker[Session]) -> None:
    client = _client(auth_db)
    session = _register_bootstrap(client)

    logout = client.post("/api/v1/auth/logout", json={"refresh_token": session["refresh_token"]})
    assert logout.status_code == 204

    refreshed = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": session["refresh_token"]}
    )
    assert refreshed.status_code == 401


def test_change_password_revokes_existing_sessions(
    auth_db: sessionmaker[Session],
) -> None:
    client = _client(auth_db)
    session = _register_bootstrap(client)

    changed = client.post(
        "/api/v1/auth/password",
        json={"current_password": _STRONG_PASSWORD, "new_password": "另一个长密码-2026"},
        headers=_bearer(session["access_token"]),
    )
    assert changed.status_code == 204, changed.text

    refreshed = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": session["refresh_token"]}
    )
    assert refreshed.status_code == 401

    old_password = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ddp.local", "password": _STRONG_PASSWORD},
    )
    assert old_password.status_code == 401

    new_password = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ddp.local", "password": "另一个长密码-2026"},
    )
    assert new_password.status_code == 200


def test_non_admin_cannot_manage_users(auth_db: sessionmaker[Session]) -> None:
    client = _client(auth_db)
    admin_session = _register_bootstrap(client)
    admin_headers = _bearer(admin_session["access_token"])

    created = client.post(
        "/api/v1/users",
        json={
            "email": "member@ddp.local",
            "password": _STRONG_PASSWORD,
            "display_name": "普通成员",
            "platform_role": "member",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text

    member_login = client.post(
        "/api/v1/auth/login",
        json={"email": "member@ddp.local", "password": _STRONG_PASSWORD},
    )
    member_headers = _bearer(member_login.json()["access_token"])

    assert client.get("/api/v1/users", headers=member_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/users",
            json={
                "email": "x@ddp.local",
                "password": _STRONG_PASSWORD,
                "display_name": "x",
            },
            headers=member_headers,
        ).status_code
        == 403
    )


def test_admin_can_create_list_and_disable_users(
    auth_db: sessionmaker[Session],
) -> None:
    client = _client(auth_db)
    admin_headers = _bearer(_register_bootstrap(client)["access_token"])

    created = client.post(
        "/api/v1/users",
        json={
            "email": "temp@ddp.local",
            "password": _STRONG_PASSWORD,
            "display_name": "临时账号",
            "platform_role": "member",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["user_id"]

    listing = client.get("/api/v1/users", headers=admin_headers)
    assert listing.status_code == 200
    emails = {item["email"] for item in listing.json()["items"]}
    assert {"admin@ddp.local", "temp@ddp.local"} <= emails

    disabled = client.patch(
        f"/api/v1/users/{user_id}",
        json={"status": "DISABLED"},
        headers={**admin_headers, "If-Match": '"1"'},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "DISABLED"
    assert disabled.json()["version"] == 2

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "temp@ddp.local", "password": _STRONG_PASSWORD},
    )
    assert login.status_code == 403
    assert login.json()["error"]["code"] == "account_disabled"


def test_patch_requires_if_match(auth_db: sessionmaker[Session]) -> None:
    client = _client(auth_db)
    admin = _register_bootstrap(client)
    response = client.patch(
        f"/api/v1/users/{admin['user']['user_id']}",
        json={"display_name": "改名"},
        headers=_bearer(admin["access_token"]),
    )
    assert response.status_code == 428


def test_admin_cannot_disable_self(auth_db: sessionmaker[Session]) -> None:
    client = _client(auth_db)
    admin = _register_bootstrap(client)
    response = client.patch(
        f"/api/v1/users/{admin['user']['user_id']}",
        json={"status": "DISABLED"},
        headers={**_bearer(admin["access_token"]), "If-Match": '"1"'},
    )
    assert response.status_code == 409


def test_admin_reset_password_allows_new_login(
    auth_db: sessionmaker[Session],
) -> None:
    client = _client(auth_db)
    admin = _register_bootstrap(client)
    admin_headers = _bearer(admin["access_token"])

    created = client.post(
        "/api/v1/users",
        json={
            "email": "reset@ddp.local",
            "password": _STRONG_PASSWORD,
            "display_name": "待重置",
        },
        headers=admin_headers,
    )
    user_id = created.json()["user_id"]

    reset = client.post(
        f"/api/v1/users/{user_id}/password-reset",
        json={"new_password": "重置后的长密码-2026"},
        headers=admin_headers,
    )
    assert reset.status_code == 204, reset.text

    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "reset@ddp.local", "password": _STRONG_PASSWORD},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "reset@ddp.local", "password": "重置后的长密码-2026"},
        ).status_code
        == 200
    )


def test_bootstrap_token_is_required_when_configured(
    auth_db: sessionmaker[Session],
) -> None:
    settings = _BASE_SETTINGS.model_copy(update={"auth_bootstrap_token": "init-only-token"})
    client = _client(auth_db, settings=settings)

    missing = client.post(
        "/api/v1/auth/register",
        json={
            "email": "admin@ddp.local",
            "password": _STRONG_PASSWORD,
            "display_name": "引导管理员",
        },
    )
    assert missing.status_code == 403

    accepted = client.post(
        "/api/v1/auth/register",
        json={
            "email": "admin@ddp.local",
            "password": _STRONG_PASSWORD,
            "display_name": "引导管理员",
            "bootstrap_token": "init-only-token",
        },
    )
    assert accepted.status_code == 201, accepted.text


def test_unknown_user_me_is_404(auth_db: sessionmaker[Session]) -> None:
    """令牌有效但目录里没有该用户：如实 404，不凭空造资料。"""
    client = _client(auth_db, principal=Principal(user_id=uuid4()))
    response = client.get("/api/v1/me")
    assert response.status_code == 404


def test_demoting_admin_revokes_their_refresh_tokens(
    auth_db: sessionmaker[Session],
) -> None:
    """风险闭环：管理员被降权后，其刷新令牌必须立即失效。

    授权判定读令牌声明（与 ``/me`` 同源），所以**已经签发**的访问令牌在到期前
    仍然有效——这是有意的取舍（每请求查一次库换 60 分钟一致性）。但刷新令牌
    必须立刻吊销：否则被降权的人可以无限续期，权限变更永远不生效。
    """
    client = _client(auth_db)
    admin = _register_bootstrap(client)
    admin_headers = _bearer(admin["access_token"])

    # 另建一个管理员，避免触发"必须保留一个管理员"的兜底。
    second = client.post(
        "/api/v1/users",
        json={
            "email": "second-admin@ddp.local",
            "password": _STRONG_PASSWORD,
            "display_name": "第二管理员",
            "platform_role": "admin",
        },
        headers=admin_headers,
    )
    assert second.status_code == 201, second.text
    second_id = second.json()["user_id"]

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "second-admin@ddp.local", "password": _STRONG_PASSWORD},
    )
    assert login.status_code == 200, login.text
    second_refresh = login.json()["refresh_token"]

    demoted = client.patch(
        f"/api/v1/users/{second_id}",
        json={"platform_role": "member"},
        headers={**admin_headers, "If-Match": '"1"'},
    )
    assert demoted.status_code == 200, demoted.text
    assert demoted.json()["platform_role"] == "member"

    # 刷新令牌已被吊销：续期必须失败，且是 401 而不是 500。
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": second_refresh})
    assert refreshed.status_code == 401
    assert refreshed.json()["error"]["code"] in {
        "refresh_token_invalid",
        "refresh_token_reused",
    }
