"""标注记录新增可选帧闭区间定位；历史记录摘要保持原状。

Revision ID: 0095
Revises: 0094
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0095"
down_revision = "0094"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("annotation_records") as batch:
        batch.add_column(
            sa.Column(
                "frame_span",
                sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
                nullable=True,
            )
        )


def downgrade() -> None:
    connection = op.get_bind()
    populated = connection.execute(
        sa.text("SELECT COUNT(*) FROM annotation_records WHERE frame_span IS NOT NULL")
    ).scalar_one()
    if populated:
        raise RuntimeError("存在已定位帧的标注记录，回滚前须先保全并清理，拒绝丢失数据")
    with op.batch_alter_table("annotation_records") as batch:
        batch.drop_column("frame_span")
