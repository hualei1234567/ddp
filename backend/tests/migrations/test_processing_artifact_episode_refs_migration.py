"""0096 迁移静态检查：不执行 Alembic upgrade/downgrade。

迁移测试的 SQLite 约定并不适合在这里再次执行整条历史迁移链；本文件只导入
迁移模块并检查声明与 DDL 源码，确保 0096 的链路、复合约束、索引和保护性
降级逻辑在代码审查后仍有可执行的 CI 证据。
"""

from __future__ import annotations

import ast
import importlib
import inspect

MIGRATION = "migrations.versions.0096_processing_artifact_episode_refs"


def _load_migration():
    return importlib.import_module(MIGRATION)


def _compact_source(module: object) -> str:
    return "".join(inspect.getsource(module).split())


def test_revision_chain_is_pinned_to_0095() -> None:
    migration = _load_migration()

    assert migration.revision == "0096"
    assert migration.down_revision == "0095"


def test_migration_declares_project_scoped_composite_foreign_keys_and_checks() -> None:
    source = _compact_source(_load_migration())

    assert (
        'sa.ForeignKeyConstraint(["project_id","artifact_id"],'
        '["processing_artifacts.project_id","processing_artifacts.id"]'
    ) in source
    assert (
        'sa.ForeignKeyConstraint(["project_id","episode_id"],'
        '["episodes.project_id","episodes.id"]'
    ) in source
    assert 'sa.CheckConstraint("demo_index>=0",name="demo_index_non_negative")' in source
    assert 'sa.CheckConstraint("episode_version>=1",name="episode_version_positive")' in source
    assert "length(episode_manifest_sha256)=71" in source
    assert "ANDsubstr(episode_manifest_sha256,1,7)='sha256:'" in source
    assert 'name="episode_manifest_sha256_format"' in source


def test_migration_declares_both_binding_query_indexes() -> None:
    source = _compact_source(_load_migration())

    assert (
        "op.create_index(_REFS_ARTIFACT_INDEX,_REFS_TABLE,"
        '["project_id","artifact_id","demo_index"],unique=False,)'
    ) in source
    assert (
        "op.create_index(_REFS_EPISODE_INDEX,_REFS_TABLE,"
        '["project_id","episode_id","episode_version","artifact_id"],unique=False,)'
    ) in source


def test_downgrade_static_guard_rejects_non_empty_binding_table() -> None:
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

    assert "SELECTCOUNT(*)FROM{_REFS_TABLE}" in compact
    assert "ifbound_count:" in compact
    assert "raiseRuntimeError(" in compact
    assert "drop_table(_REFS_TABLE)" in compact
