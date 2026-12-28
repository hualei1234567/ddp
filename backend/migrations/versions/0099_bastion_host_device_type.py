"""新增安全的跳板机设备类型。"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0099"
down_revision = "0098"
branch_labels = None
depends_on = None

_TABLE = "devices"
_COLUMN = "device_type"
_CHECK = "device_type_allowed"
_BASTION = "BASTION_HOST"
_VALUES = "'COMPUTE', 'CONTROLLER', 'CAMERA_RIG', 'TELEOP', 'GRIPPER', 'BASTION_HOST', 'OTHER'"
_OLD_VALUES = "'COMPUTE', 'CONTROLLER', 'CAMERA_RIG', 'TELEOP', 'GRIPPER', 'OTHER'"


def _constraint_name(connection: sa.Connection) -> str | None:
    for item in sa.inspect(connection).get_check_constraints(_TABLE):
        name = item.get("name")
        sqltext = str(item.get("sqltext") or "")
        if name == _CHECK or _COLUMN in sqltext:
            return name or _CHECK
    return None


def _replace_check(connection: sa.Connection, expression: str) -> None:
    if connection.dialect.name == "sqlite":
        with op.batch_alter_table(_TABLE, recreate="always") as batch:
            if _constraint_name(connection):
                batch.drop_constraint(_CHECK, type_="check")
            batch.create_check_constraint(_CHECK, expression)
    else:
        if _constraint_name(connection):
            op.drop_constraint(_CHECK, _TABLE, type_="check")
        op.create_check_constraint(_CHECK, _TABLE, expression)


def upgrade() -> None:
    _replace_check(op.get_bind(), f"{_COLUMN} IN ({_VALUES})")


def downgrade() -> None:
    connection = op.get_bind()
    count = connection.execute(
        sa.text(
            f"SELECT COUNT(*) FROM {_TABLE} WHERE {_COLUMN} = :bastion"  # noqa: S608
        ),
        {"bastion": _BASTION},
    ).scalar_one()
    if count:
        raise RuntimeError(f"devices 中仍有 {count} 条跳板机设备，拒绝回滚以避免丢失类型事实")
    _replace_check(connection, f"{_COLUMN} IN ({_OLD_VALUES})")
