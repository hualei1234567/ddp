"""0097 provenance 迁移静态检查；不执行 Alembic upgrade/downgrade。"""

from __future__ import annotations

import ast
import importlib
import inspect

MIGRATION = "migrations.versions.0097_processing_artifact_provenance"


def _load_migration():
    return importlib.import_module(MIGRATION)


def _compact_source(module: object) -> str:
    return "".join(inspect.getsource(module).split())


def test_revision_chain_is_pinned_to_0096() -> None:
    migration = _load_migration()

    assert migration.revision == "0097"
    assert migration.down_revision == "0096"


def test_upgrade_only_adds_json_column_with_empty_object_default() -> None:
    migration = _load_migration()
    source = inspect.getsource(migration)
    tree = ast.parse(source)
    upgrade = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == "upgrade"
    )
    source = ast.get_source_segment(source, upgrade) or ""
    source = "".join(source.split())

    assert "op.add_column(_TABLE,sa.Column(_COLUMN," in source
    assert 'sa.JSON().with_variant(postgresql.JSONB(),"postgresql")' in source
    assert "nullable=False" in source
    assert "server_default=sa.text(\"'{}'\")" in source
    assert "UPDATE" not in source


def test_downgrade_refuses_to_drop_non_empty_provenance() -> None:
    migration = _load_migration()
    source = inspect.getsource(migration)
    tree = ast.parse(source)
    downgrade = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == "downgrade"
    )
    downgrade_source = ast.get_source_segment(source, downgrade) or ""
    compact = "".join(downgrade_source.split())

    assert "SELECTCOUNT(*)FROM{_TABLE}" in compact
    assert "WHERE{_COLUMN}ISNOTNULL" in compact
    assert "AND{_COLUMN}<>'{{}}'" in compact
    assert "ifpopulated:" in compact
    assert "raiseRuntimeError(" in compact
    assert "drop_column(_TABLE,_COLUMN)" in compact
