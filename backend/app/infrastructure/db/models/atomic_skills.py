"""原子技能库与标注原子动作关联 ORM 模型。"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.base import Base


class AtomicSkillExpertModel(Base):
    """原子技能库：可扩展的原子技能专家表。"""

    __tablename__ = "atomic_skill_experts"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "action_id",
            "version",
            name="uq_atomic_skill_project_action_version",
        ),
        Index("ix_atomic_skill_experts_project_enabled", "project_id", "enabled"),
        Index("ix_atomic_skill_experts_project_expert", "project_id", "expert_key"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    action_id: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    fps_min: Mapped[float] = mapped_column(Float, nullable=False)
    fps_max: Mapped[float] = mapped_column(Float, nullable=False)
    fps_min_inclusive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    fps_max_inclusive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    expert_key: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    extension_config: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    created_by: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    updated_by: Mapped[UUID] = mapped_column(Uuid, nullable=False)


class AnnotationAtomicActionModel(Base):
    """标注对象 ↔ 原子动作 ↔ 帧率区间关联表（零侵入现有标注表）。"""

    __tablename__ = "annotation_atomic_actions"
    __table_args__ = (
        Index(
            "ix_annotation_atomic_actions_target",
            "project_id",
            "target_type",
            "target_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    skill_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("atomic_skill_experts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    action_id: Mapped[str] = mapped_column(String(128), nullable=False)
    skill_version: Mapped[int] = mapped_column(Integer, nullable=False)
    fps_min: Mapped[float] = mapped_column(Float, nullable=False)
    fps_max: Mapped[float] = mapped_column(Float, nullable=False)
    fps_min_inclusive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    fps_max_inclusive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    match_level: Mapped[str] = mapped_column(String(32), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    created_by: Mapped[UUID] = mapped_column(Uuid, nullable=False)
