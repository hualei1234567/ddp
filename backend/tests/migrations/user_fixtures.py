"""迁移测试造用户：只写"该迁移版本当时已存在"的列。

为什么不能用 ``session.add(User(...))``
----------------------------------------
ORM 的 unit-of-work 会把**当前模型**的全部可空列（``email`` / ``password_hash`` /
``locked_until`` / ``last_login_at``）一并写进 INSERT，并用 RETURNING 取回带
server_default 的列。在 0089 之前的库上，这直接报
``table users has no column named email``。

迁移测试必须与当前 ORM 形态解耦（同 ``test_calibration_target_guards_migration``
对 ``Project`` 的既有处理），因此统一走 Core INSERT，只显式给 ``id`` 与
``display_name`` 两列——这两列从 0002 就存在。
"""

from __future__ import annotations

from uuid import UUID

from app.infrastructure.db.models.identity import User
from sqlalchemy import insert
from sqlalchemy.orm import Session


def insert_user(session: Session, *, user_id: UUID, display_name: str) -> None:
    session.execute(insert(User.__table__).values(id=user_id, display_name=display_name))


__all__ = ["insert_user"]
