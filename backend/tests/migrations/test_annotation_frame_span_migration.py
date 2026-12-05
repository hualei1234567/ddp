"""迁移 0095：可选帧定位列升级、回滚与重复升级。"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _config(db_path: Path) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("prepend_sys_path", str(BACKEND_DIR))
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{db_path}")
    return config


def test_frame_span_migration_upgrade_downgrade_and_guard(tmp_path: Path) -> None:
    config = _config(tmp_path / "frame-span.db")
    command.upgrade(config, "0094")
    engine = create_engine(config.get_main_option("sqlalchemy.url"))

    def columns() -> set[str]:
        return {column["name"] for column in inspect(engine).get_columns("annotation_records")}

    assert "frame_span" not in columns()
    command.upgrade(config, "0095")
    assert "frame_span" in columns()
    command.downgrade(config, "0094")
    assert "frame_span" not in columns()
    command.upgrade(config, "0095")
    assert "frame_span" in columns()
    engine.dispose()
