"""迁移测试：0089 账号凭据列与 ``auth_refresh_tokens`` 可升级、可回滚。

关键断言：

- 存量用户（0002 只有 id/display_name）升级后 ``platform_role='member'`` /
  ``status='ACTIVE'`` / ``email IS NULL`` / ``version=1``，不被强制改写；
- 约束名与 ORM ``create_all`` 路径一致（``ck_users_*``，不是双重前缀）；
- ``email`` 唯一约束允许多行 NULL；
- downgrade 回到 0088 后 users 表恢复原状、刷新令牌表整体回收，
  再次 upgrade 仍然成功（可往复）。
"""

from __future__ import annotations

import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

BACKEND_DIR = Path(__file__).resolve().parents[2]
PREVIOUS_REVISION = "0088"
NEW_COLUMNS = {
    "platform_role",
    "email",
    "password_hash",
    "status",
    "failed_login_attempts",
    "locked_until",
    "last_login_at",
    "version",
}


def _config(db_path: Path) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("prepend_sys_path", str(BACKEND_DIR))
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{db_path}")
    return config


def _engine(db_path: Path):
    return create_engine(f"sqlite+pysqlite:///{db_path}")


def _columns(db_path: Path, table: str) -> set[str]:
    engine = _engine(db_path)
    try:
        return {column["name"] for column in inspect(engine).get_columns(table)}
    finally:
        engine.dispose()


def _check_names(db_path: Path, table: str) -> set[str]:
    engine = _engine(db_path)
    try:
        return {str(item["name"]) for item in inspect(engine).get_check_constraints(table)}
    finally:
        engine.dispose()


def _table_names(db_path: Path) -> set[str]:
    engine = _engine(db_path)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def _insert_legacy_user(db_path: Path, user_id: uuid.UUID) -> None:
    engine = _engine(db_path)
    try:
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO users (id, display_name) VALUES (:id, :name)"),
                {"id": user_id.hex, "name": "存量用户"},
            )
    finally:
        engine.dispose()


def test_auth_credentials_migration_round_trip(tmp_path: Path) -> None:
    db_path = tmp_path / "auth.db"
    config = _config(db_path)
    user_id = uuid.uuid4()

    command.upgrade(config, PREVIOUS_REVISION)
    assert "email" not in _columns(db_path, "users")
    assert "auth_refresh_tokens" not in _table_names(db_path)
    _insert_legacy_user(db_path, user_id)

    command.upgrade(config, "head")
    assert NEW_COLUMNS <= _columns(db_path, "users")
    assert "auth_refresh_tokens" in _table_names(db_path)

    checks = _check_names(db_path, "users")
    # 约束名走 op.f() 全名：不能变成 ck_users_ck_users_*。
    assert "ck_users_status_allowed" in checks
    assert "ck_users_platform_role_allowed" in checks
    assert "ck_users_version_positive" in checks
    assert "ck_users_failed_attempts_non_negative" in checks

    engine = _engine(db_path)
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT platform_role, status, email, password_hash, "
                    "failed_login_attempts, version FROM users WHERE id = :id"
                ),
                {"id": user_id.hex},
            ).one()
    finally:
        engine.dispose()

    assert row[0] == "member"
    assert row[1] == "ACTIVE"
    assert row[2] is None
    assert row[3] is None
    assert row[4] == 0
    assert row[5] == 1


def test_email_unique_allows_multiple_nulls(tmp_path: Path) -> None:
    db_path = tmp_path / "auth-null-email.db"
    config = _config(db_path)
    command.upgrade(config, "head")

    engine = _engine(db_path)
    try:
        with engine.begin() as connection:
            for name in ("甲", "乙"):
                connection.execute(
                    text(
                        "INSERT INTO users (id, display_name, platform_role, status, "
                        "failed_login_attempts, version) VALUES (:id, :name, 'member', "
                        "'ACTIVE', 0, 1)"
                    ),
                    {"id": uuid.uuid4().hex, "name": name},
                )
    finally:
        engine.dispose()

    # 同一个邮箱不能重复：唯一约束真实生效。
    engine = _engine(db_path)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id, display_name, email, platform_role, status, "
                    "failed_login_attempts, version) VALUES (:id, '丙', 'dup@ddp.local', "
                    "'member', 'ACTIVE', 0, 1)"
                ),
                {"id": uuid.uuid4().hex},
            )
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id, display_name, email, platform_role, status, "
                    "failed_login_attempts, version) VALUES (:id, '丁', 'dup@ddp.local', "
                    "'member', 'ACTIVE', 0, 1)"
                ),
                {"id": uuid.uuid4().hex},
            )
    except IntegrityError:
        pass
    else:  # pragma: no cover - 约束失效时明确失败
        raise AssertionError("重复邮箱应触发唯一约束")
    finally:
        engine.dispose()


def test_downgrade_restores_previous_schema(tmp_path: Path) -> None:
    db_path = tmp_path / "auth-down.db"
    config = _config(db_path)
    user_id = uuid.uuid4()

    command.upgrade(config, "head")
    _insert_legacy_user(db_path, user_id)

    command.downgrade(config, PREVIOUS_REVISION)
    assert not (NEW_COLUMNS & _columns(db_path, "users"))
    assert "auth_refresh_tokens" not in _table_names(db_path)

    engine = _engine(db_path)
    try:
        with engine.connect() as connection:
            remaining = connection.execute(
                text("SELECT COUNT(*) FROM users WHERE id = :id"), {"id": user_id.hex}
            ).scalar_one()
    finally:
        engine.dispose()
    assert remaining == 1, "回滚不得删除既有用户行"

    # 可往复：再次升级仍成功。
    command.upgrade(config, "head")
    assert NEW_COLUMNS <= _columns(db_path, "users")
