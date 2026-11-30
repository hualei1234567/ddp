"""迁移测试：0090 项目 Token 预算配置表可升级、可回滚。

关键断言：
- 升级后表存在，``project_id`` 唯一索引生效（一个项目一行）；
- ``warning_ratio`` 的 CHECK 拒绝 0 与 >1；
- 所有上限列可空（``NULL`` = 该维度不设预算，不是 0）；
- downgrade 回到 0089 后表整体回收，再次 upgrade 仍成功。
"""

from __future__ import annotations

import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

BACKEND_DIR = Path(__file__).resolve().parents[2]
PREVIOUS_REVISION = "0089"
_TABLE = "project_token_budgets"


def _config(db_path: Path) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("prepend_sys_path", str(BACKEND_DIR))
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{db_path}")
    return config


def _engine(db_path: Path):
    return create_engine(f"sqlite+pysqlite:///{db_path}")


def _table_names(db_path: Path) -> set[str]:
    engine = _engine(db_path)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def _columns(db_path: Path) -> set[str]:
    engine = _engine(db_path)
    try:
        return {column["name"] for column in inspect(engine).get_columns(_TABLE)}
    finally:
        engine.dispose()


def _seed_project(db_path: Path, project_id: uuid.UUID) -> None:
    engine = _engine(db_path)
    try:
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO projects (id, code, name) VALUES (:id, :code, :name)"),
                {"id": project_id.hex, "code": "budget-proj", "name": "预算项目"},
            )
    finally:
        engine.dispose()


def test_token_budget_migration_round_trip(tmp_path: Path) -> None:
    db_path = tmp_path / "budget.db"
    config = _config(db_path)
    project_id = uuid.uuid4()

    command.upgrade(config, PREVIOUS_REVISION)
    assert _TABLE not in _table_names(db_path)
    _seed_project(db_path, project_id)

    command.upgrade(config, "head")
    assert _TABLE in _table_names(db_path)
    assert {
        "daily_tokens",
        "monthly_tokens",
        "total_tokens",
        "monthly_cost_usd",
        "total_cost_usd",
        "warning_ratio",
        "alert_enabled",
        "last_alerted_window",
        "version",
    } <= _columns(db_path)

    # 所有上限可空：只写必填列即可插入。
    engine = _engine(db_path)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO project_token_budgets "
                    "(id, project_id, warning_ratio, alert_enabled, version) "
                    "VALUES (:id, :pid, 0.8, 1, 1)"
                ),
                {"id": uuid.uuid4().hex, "pid": project_id.hex},
            )
    finally:
        engine.dispose()

    # project_id 唯一：同一项目第二行必须失败。
    engine = _engine(db_path)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO project_token_budgets "
                    "(id, project_id, warning_ratio, alert_enabled, version) "
                    "VALUES (:id, :pid, 0.8, 1, 1)"
                ),
                {"id": uuid.uuid4().hex, "pid": project_id.hex},
            )
    except IntegrityError:
        pass
    else:  # pragma: no cover
        raise AssertionError("同一项目不允许两行预算配置")
    finally:
        engine.dispose()

    command.downgrade(config, PREVIOUS_REVISION)
    assert _TABLE not in _table_names(db_path)

    command.upgrade(config, "head")
    assert _TABLE in _table_names(db_path)


def test_warning_ratio_check_rejects_out_of_range(tmp_path: Path) -> None:
    db_path = tmp_path / "budget-ratio.db"
    config = _config(db_path)
    project_id = uuid.uuid4()
    command.upgrade(config, "head")
    _seed_project(db_path, project_id)

    for ratio in ("0", "1.5"):
        engine = _engine(db_path)
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO project_token_budgets "
                        "(id, project_id, warning_ratio, alert_enabled, version) "
                        "VALUES (:id, :pid, :ratio, 1, 1)"
                    ),
                    {"id": uuid.uuid4().hex, "pid": project_id.hex, "ratio": ratio},
                )
        except IntegrityError:
            continue
        else:  # pragma: no cover
            raise AssertionError(f"warning_ratio={ratio} 应被 CHECK 拒绝")
        finally:
            engine.dispose()
