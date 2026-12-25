"""0098 loadable_scope 迁移静态检查，不执行 Alembic upgrade/downgrade。"""

from __future__ import annotations

import ast
import importlib
import inspect

MIGRATION = "migrations.versions.0098_export_job_loadable_scope"


def _load_migration():
    return importlib.import_module(MIGRATION)


def test_revision_chain_is_pinned_to_0097() -> None:
    migration = _load_migration()
    assert migration.revision == "0098"
    assert migration.down_revision == "0097"


def test_upgrade_defaults_all_historical_jobs_to_metadata_only() -> None:
    migration = _load_migration()
    source = inspect.getsource(migration)
    tree = ast.parse(source)
    upgrade = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "upgrade"
    )
    body = "".join((ast.get_source_segment(source, upgrade) or "").split())
    assert "op.add_column(_TABLE," in body
    assert "server_default=sa.text(f\"'{_DEFAULT}'\")" in body
    assert "op.create_check_constraint" in body
    assert "UPDATE" not in body


def test_downgrade_refuses_promoted_scope() -> None:
    migration = _load_migration()
    source = inspect.getsource(migration)
    tree = ast.parse(source)
    downgrade = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "downgrade"
    )
    body = "".join((ast.get_source_segment(source, downgrade) or "").split())
    assert "SELECTCOUNT(*)FROM{_TABLE}" in body
    assert "WHERE{_COLUMN}<> '{_DEFAULT}'".replace(" ", "") in body
    assert "ifpromoted:" in body
    assert "op.drop_column(_TABLE,_COLUMN)" in body
