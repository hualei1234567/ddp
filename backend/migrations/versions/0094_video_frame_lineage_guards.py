"""补齐视频帧血缘约束与项目作用域唯一性。

Revision ID: 0094
Revises: 0093
Create Date: 2026-12-04

0087 已有逐帧唯一约束，但约束未包含 project_id，且 ORM 元数据没有同步声明。
本迁移将唯一键统一为项目、资产、流、帧四元组，并限制对象引用与 SHA-256
必须成对出现；Hash 不由数据库生成，避免把伪造值当成内容证据。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0094"
down_revision = "0093"
branch_labels = None
depends_on = None

_TABLE = "video_frames"
_OLD_UNIQUE = "uq_video_frames_asset_stream_frame"
_NEW_UNIQUE = "uq_video_frames_project_asset_stream_frame"
_LINEAGE_CHECK = "ck_video_frames_lineage_pair"
_PTS_CHECK = "ck_video_frames_pts_non_negative"


def _assert_existing_rows_are_compatible(connection: sa.Connection) -> None:
    invalid_lineage = connection.execute(
        sa.text(
            "SELECT COUNT(*) FROM video_frames "
            "WHERE (frame_object_ref IS NULL) <> (frame_hash IS NULL)"
        )
    ).scalar_one()
    if invalid_lineage:
        raise RuntimeError(
            "video_frames 存在 object_ref/Hash 不成对的历史行，拒绝加约束；"
            "请先人工补齐真实对象与 Hash，禁止迁移伪造"
        )

    invalid_pts = connection.execute(
        sa.text("SELECT COUNT(*) FROM video_frames WHERE pts_seconds IS NOT NULL AND pts_seconds < 0")
    ).scalar_one()
    if invalid_pts:
        raise RuntimeError(
            "video_frames 存在负 PTS 历史行，拒绝加约束；请先人工核验解码事实"
        )


def upgrade() -> None:
    connection = op.get_bind()
    _assert_existing_rows_are_compatible(connection)
    # recreate=always 同时兼容 SQLite（不支持直接 ALTER CHECK）和 PostgreSQL；
    # Alembic 会复制既有数据、索引与默认值，失败时事务整体回滚。
    with op.batch_alter_table(_TABLE, recreate="always") as batch:
        batch.drop_constraint(_OLD_UNIQUE, type_="unique")
        batch.create_unique_constraint(
            _NEW_UNIQUE,
            ["project_id", "asset_id", "stream_id", "frame_index"],
        )
        batch.create_check_constraint(
            _LINEAGE_CHECK,
            "(frame_object_ref IS NULL AND frame_hash IS NULL) "
            "OR (frame_object_ref IS NOT NULL AND frame_hash IS NOT NULL)",
        )
        batch.create_check_constraint(
            _PTS_CHECK,
            "pts_seconds IS NULL OR pts_seconds >= 0",
        )


def downgrade() -> None:
    connection = op.get_bind()
    # 回滚前同样拒绝带有跨项目重复键的数据，避免静默截断唯一性。
    duplicate = connection.execute(
        sa.text(
            "SELECT asset_id, stream_id, frame_index, COUNT(*) FROM video_frames "
            "GROUP BY asset_id, stream_id, frame_index HAVING COUNT(*) > 1"
        )
    ).first()
    if duplicate is not None:
        raise RuntimeError(
            "video_frames 存在仅靠 project_id 区分的重复帧，无法安全回滚旧唯一键"
        )

    with op.batch_alter_table(_TABLE, recreate="always") as batch:
        batch.drop_constraint(_NEW_UNIQUE, type_="unique")
        batch.drop_constraint(_LINEAGE_CHECK, type_="check")
        batch.drop_constraint(_PTS_CHECK, type_="check")
        batch.create_unique_constraint(
            _OLD_UNIQUE,
            ["asset_id", "stream_id", "frame_index"],
        )
