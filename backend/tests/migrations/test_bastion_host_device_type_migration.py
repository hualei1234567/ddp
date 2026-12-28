"""0099 跳板机设备类型迁移静态检查。"""

from __future__ import annotations

import ast
import importlib
import inspect

MIGRATION = "migrations.versions.0099_bastion_host_device_type"


def test_revision_chain() -> None:
    migration = importlib.import_module(MIGRATION)
    assert migration.revision == "0099"
    assert migration.down_revision == "0098"


def test_upgrade_adds_bastion_to_check() -> None:
    migration = importlib.import_module(MIGRATION)
    source = inspect.getsource(migration)
    tree = ast.parse(source)
    upgrade = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "upgrade"
    )
    body = ast.get_source_segment(source, upgrade) or ""
    assert "BASTION_HOST" in source
    assert "_replace_check" in body


def test_downgrade_refuses_existing_bastions() -> None:
    migration = importlib.import_module(MIGRATION)
    source = inspect.getsource(migration)
    tree = ast.parse(source)
    downgrade = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "downgrade"
    )
    body = "".join((ast.get_source_segment(source, downgrade) or "").split())
    assert "SELECTCOUNT(*)FROM{_TABLE}WHERE{_COLUMN}=:bastion" in body
    assert "ifcount:" in body
    assert "raiseRuntimeError" in body
