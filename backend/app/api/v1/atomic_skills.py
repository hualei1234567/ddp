"""原子技能库（Atomic Skill Library）与标注原子动作关联 HTTP 路由。

提供：
1. 原子技能专家库管理：列表（支持名称/ID 搜索、专家过滤、帧率区间过滤与匹配提示）、
   注册新增、修改、停用、发布新版本；
2. 标注对象原子动作与帧率区间关联：查询（附带区间重叠提示）、创建关联、删除关联。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from app.api.deps import DbSession, get_project_scope, get_write_scope
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.domain.atomic_skills import (
    AtomicSkillError,
    FpsInterval,
    FpsMatchLevel,
    detect_interval_overlaps,
    match_expert_for_interval,
)
from app.domain.identity.models import ProjectScope
from app.infrastructure.db.models.atomic_skills import (
    AnnotationAtomicActionModel,
    AtomicSkillExpertModel,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["atomic-skills"])

ReadScope = Annotated[ProjectScope, Depends(get_project_scope)]
WriteScope = Annotated[ProjectScope, Depends(get_write_scope)]


def _utc(dt: datetime) -> datetime:
    """SQLite 读回 naive datetime 时补齐 UTC（MEM-INC-022）。"""
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


class FpsIntervalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_fps: float = Field(gt=0, description="帧率下限（fps，必须 > 0）")
    max_fps: float = Field(gt=0, description="帧率上限（fps，必须 > 0）")
    min_inclusive: bool = Field(default=True, description="下限是否闭区间")
    max_inclusive: bool = Field(default=True, description="上限是否闭区间")

    def to_domain(self) -> FpsInterval:
        try:
            return FpsInterval(
                min_fps=self.min_fps,
                max_fps=self.max_fps,
                min_inclusive=self.min_inclusive,
                max_inclusive=self.max_inclusive,
            )
        except AtomicSkillError as exc:
            raise ValidationFailedError(str(exc)) from exc


class FpsIntervalOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_fps: float
    max_fps: float
    min_inclusive: bool
    max_inclusive: bool
    label: str


class AtomicSkillCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1, max_length=128, description="原子动作唯一业务 ID")
    name: str = Field(min_length=1, max_length=200, description="原子动作名称")
    description: str = Field(default="", max_length=2000, description="功能描述")
    fps_interval: FpsIntervalIn = Field(description="适用帧率区间（fps）")
    expert_key: str = Field(min_length=1, max_length=128, description="所属专家标识")
    version: int = Field(default=1, ge=1, description="版本号（默认 1）")
    enabled: bool = Field(default=True, description="是否启用")
    extension_config: dict[str, object] = Field(
        default_factory=dict, description="扩展配置入口 JSON"
    )


class AtomicSkillUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    fps_interval: FpsIntervalIn | None = None
    expert_key: str | None = Field(default=None, min_length=1, max_length=128)
    enabled: bool | None = None
    extension_config: dict[str, object] | None = None


class AtomicSkillVersionCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    fps_interval: FpsIntervalIn | None = None
    expert_key: str | None = Field(default=None, min_length=1, max_length=128)
    enabled: bool = Field(default=True)
    extension_config: dict[str, object] | None = None


class AtomicSkillOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: UUID
    project_id: UUID
    action_id: str
    name: str
    description: str
    fps_interval: FpsIntervalOut
    expert_key: str
    version: int
    enabled: bool
    extension_config: dict[str, object]
    match_level: str | None
    overlap_warning: str | None
    created_at: datetime
    updated_at: datetime
    created_by: UUID
    updated_by: UUID


class AtomicSkillListOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    items: list[AtomicSkillOut]


class AnnotationAtomicActionCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: Literal["ASSIGNMENT", "EPISODE", "RECORD"] = Field(
        default="ASSIGNMENT", description="标注对象类型"
    )
    target_id: UUID = Field(description="标注对象 ID")
    skill_id: UUID = Field(description="选中的原子技能专家 ID")
    fps_interval: FpsIntervalIn = Field(description="标注指定的帧率区间")
    notes: str | None = Field(default=None, max_length=1000, description="标注备注")


class IntervalOverlapWarningOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    binding_a_id: UUID
    action_a_id: str
    binding_b_id: UUID
    action_b_id: str
    message: str


class AnnotationAtomicActionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    binding_id: UUID
    project_id: UUID
    target_type: str
    target_id: UUID
    skill_id: UUID
    action_id: str
    skill_name: str
    skill_version: int
    expert_key: str
    fps_interval: FpsIntervalOut
    match_level: str
    match_warning: str | None
    notes: str | None
    created_at: datetime
    created_by: UUID


class AnnotationAtomicActionListOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    items: list[AnnotationAtomicActionOut]
    interval_overlap_warnings: list[IntervalOverlapWarningOut]


def _skill_to_out(
    row: AtomicSkillExpertModel,
    *,
    match_level: FpsMatchLevel | None = None,
    overlap_warning: str | None = None,
) -> AtomicSkillOut:
    iv = FpsInterval(
        min_fps=row.fps_min,
        max_fps=row.fps_max,
        min_inclusive=bool(row.fps_min_inclusive),
        max_inclusive=bool(row.fps_max_inclusive),
    )
    return AtomicSkillOut(
        skill_id=row.id,
        project_id=row.project_id,
        action_id=row.action_id,
        name=row.name,
        description=row.description,
        fps_interval=FpsIntervalOut(
            min_fps=iv.min_fps,
            max_fps=iv.max_fps,
            min_inclusive=iv.min_inclusive,
            max_inclusive=iv.max_inclusive,
            label=iv.format_label(),
        ),
        expert_key=row.expert_key,
        version=row.version,
        enabled=bool(row.enabled),
        extension_config=dict(row.extension_config or {}),
        match_level=match_level.value if match_level is not None else None,
        overlap_warning=overlap_warning,
        created_at=_utc(row.created_at),
        updated_at=_utc(row.updated_at),
        created_by=row.created_by,
        updated_by=row.updated_by,
    )


@router.get("/atomic-skills", response_model=AtomicSkillListOut)
def list_atomic_skills(
    scope: ReadScope,
    session: DbSession,
    q: Annotated[str | None, Query(max_length=128)] = None,
    expert_key: Annotated[str | None, Query(max_length=128)] = None,
    enabled: bool | None = None,
    fps_min: Annotated[float | None, Query(gt=0)] = None,
    fps_max: Annotated[float | None, Query(gt=0)] = None,
    fps_min_inclusive: bool = True,
    fps_max_inclusive: bool = True,
) -> AtomicSkillListOut:
    """查询原子技能专家库，支持按名称/ID 搜索、专家标识过滤、启用状态与帧率区间过滤。"""
    target_interval: FpsInterval | None = None
    if fps_min is not None or fps_max is not None:
        if fps_min is None or fps_max is None:
            raise ValidationFailedError("按帧率区间过滤时必须同时提供 fps_min 与 fps_max")
        try:
            target_interval = FpsInterval(
                min_fps=fps_min,
                max_fps=fps_max,
                min_inclusive=fps_min_inclusive,
                max_inclusive=fps_max_inclusive,
            )
        except AtomicSkillError as exc:
            raise ValidationFailedError(str(exc)) from exc

    stmt = select(AtomicSkillExpertModel).where(
        AtomicSkillExpertModel.project_id == scope.project_id
    )
    if enabled is not None:
        stmt = stmt.where(AtomicSkillExpertModel.enabled.is_(enabled))
    if expert_key:
        stmt = stmt.where(AtomicSkillExpertModel.expert_key == expert_key)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                AtomicSkillExpertModel.action_id.ilike(pattern),
                AtomicSkillExpertModel.name.ilike(pattern),
                AtomicSkillExpertModel.description.ilike(pattern),
            )
        )
    stmt = stmt.order_by(
        AtomicSkillExpertModel.action_id.asc(),
        AtomicSkillExpertModel.version.desc(),
    )
    rows = session.scalars(stmt).all()

    items: list[AtomicSkillOut] = []
    for row in rows:
        if target_interval is not None:
            expert_iv = FpsInterval(
                min_fps=row.fps_min,
                max_fps=row.fps_max,
                min_inclusive=bool(row.fps_min_inclusive),
                max_inclusive=bool(row.fps_max_inclusive),
            )
            level, warning = match_expert_for_interval(expert_iv, target_interval)
            if level is FpsMatchLevel.DISJOINT:
                continue
            items.append(_skill_to_out(row, match_level=level, overlap_warning=warning))
        else:
            items.append(_skill_to_out(row))

    # 若按帧率过滤，优先展示 EXACT_COVER，其次 PARTIAL_OVERLAP
    if target_interval is not None:
        items.sort(key=lambda x: (0 if x.match_level == FpsMatchLevel.EXACT_COVER.value else 1))

    return AtomicSkillListOut(total=len(items), items=items)


@router.post("/atomic-skills", response_model=AtomicSkillOut, status_code=201)
def create_atomic_skill(
    payload: AtomicSkillCreateIn,
    scope: WriteScope,
    session: DbSession,
) -> AtomicSkillOut:
    """新增/注册原子技能专家（统一注册扩展入口）。"""
    iv = payload.fps_interval.to_domain()
    existing = session.scalar(
        select(AtomicSkillExpertModel).where(
            AtomicSkillExpertModel.project_id == scope.project_id,
            AtomicSkillExpertModel.action_id == payload.action_id.strip(),
            AtomicSkillExpertModel.version == payload.version,
        )
    )
    if existing is not None:
        raise ConflictError(f"原子动作 {payload.action_id} 版本 v{payload.version} 已存在")
    now = datetime.now(UTC)
    row = AtomicSkillExpertModel(
        id=uuid4(),
        project_id=scope.project_id,
        action_id=payload.action_id.strip(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        fps_min=iv.min_fps,
        fps_max=iv.max_fps,
        fps_min_inclusive=iv.min_inclusive,
        fps_max_inclusive=iv.max_inclusive,
        expert_key=payload.expert_key.strip(),
        version=payload.version,
        enabled=payload.enabled,
        extension_config=dict(payload.extension_config),
        created_at=now,
        updated_at=now,
        created_by=scope.actor_id,
        updated_by=scope.actor_id,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return _skill_to_out(row)


@router.patch("/atomic-skills/{skill_id}", response_model=AtomicSkillOut)
def update_atomic_skill(
    skill_id: UUID,
    payload: AtomicSkillUpdateIn,
    scope: WriteScope,
    session: DbSession,
) -> AtomicSkillOut:
    """修改原子技能专家信息或启用状态。"""
    row = session.scalar(
        select(AtomicSkillExpertModel).where(
            AtomicSkillExpertModel.project_id == scope.project_id,
            AtomicSkillExpertModel.id == skill_id,
        )
    )
    if row is None:
        raise NotFoundError("原子技能专家不存在")

    if payload.name is not None:
        row.name = payload.name.strip()
    if payload.description is not None:
        row.description = payload.description.strip()
    if payload.fps_interval is not None:
        iv = payload.fps_interval.to_domain()
        row.fps_min = iv.min_fps
        row.fps_max = iv.max_fps
        row.fps_min_inclusive = iv.min_inclusive
        row.fps_max_inclusive = iv.max_inclusive
    if payload.expert_key is not None:
        row.expert_key = payload.expert_key.strip()
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.extension_config is not None:
        row.extension_config = dict(payload.extension_config)

    row.updated_at = datetime.now(UTC)
    row.updated_by = scope.actor_id
    session.commit()
    session.refresh(row)
    return _skill_to_out(row)


@router.post("/atomic-skills/{skill_id}/disable", response_model=AtomicSkillOut)
def disable_atomic_skill(
    skill_id: UUID,
    scope: WriteScope,
    session: DbSession,
) -> AtomicSkillOut:
    """停用原子技能专家（不影响已有标注关联）。"""
    row = session.scalar(
        select(AtomicSkillExpertModel).where(
            AtomicSkillExpertModel.project_id == scope.project_id,
            AtomicSkillExpertModel.id == skill_id,
        )
    )
    if row is None:
        raise NotFoundError("原子技能专家不存在")
    row.enabled = False
    row.updated_at = datetime.now(UTC)
    row.updated_by = scope.actor_id
    session.commit()
    session.refresh(row)
    return _skill_to_out(row)


@router.post(
    "/atomic-skills/{skill_id}/versions",
    response_model=AtomicSkillOut,
    status_code=201,
)
def publish_atomic_skill_version(
    skill_id: UUID,
    payload: AtomicSkillVersionCreateIn,
    scope: WriteScope,
    session: DbSession,
) -> AtomicSkillOut:
    """基于已有原子技能专家发布新版本（自动递增版本号）。"""
    base = session.scalar(
        select(AtomicSkillExpertModel).where(
            AtomicSkillExpertModel.project_id == scope.project_id,
            AtomicSkillExpertModel.id == skill_id,
        )
    )
    if base is None:
        raise NotFoundError("源原子技能专家不存在")

    max_ver = session.scalar(
        select(func.max(AtomicSkillExpertModel.version)).where(
            AtomicSkillExpertModel.project_id == scope.project_id,
            AtomicSkillExpertModel.action_id == base.action_id,
        )
    )
    next_version = int(max_ver or base.version) + 1
    iv = (
        payload.fps_interval.to_domain()
        if payload.fps_interval is not None
        else FpsInterval(
            min_fps=base.fps_min,
            max_fps=base.fps_max,
            min_inclusive=bool(base.fps_min_inclusive),
            max_inclusive=bool(base.fps_max_inclusive),
        )
    )
    now = datetime.now(UTC)
    new_row = AtomicSkillExpertModel(
        id=uuid4(),
        project_id=scope.project_id,
        action_id=base.action_id,
        name=(payload.name.strip() if payload.name is not None else base.name),
        description=(
            payload.description.strip() if payload.description is not None else base.description
        ),
        fps_min=iv.min_fps,
        fps_max=iv.max_fps,
        fps_min_inclusive=iv.min_inclusive,
        fps_max_inclusive=iv.max_inclusive,
        expert_key=(
            payload.expert_key.strip() if payload.expert_key is not None else base.expert_key
        ),
        version=next_version,
        enabled=payload.enabled,
        extension_config=(
            dict(payload.extension_config)
            if payload.extension_config is not None
            else dict(base.extension_config or {})
        ),
        created_at=now,
        updated_at=now,
        created_by=scope.actor_id,
        updated_by=scope.actor_id,
    )
    session.add(new_row)
    session.commit()
    session.refresh(new_row)
    return _skill_to_out(new_row)


@router.get("/annotation-atomic-actions", response_model=AnnotationAtomicActionListOut)
def list_annotation_atomic_actions(
    target_id: UUID,
    scope: ReadScope,
    session: DbSession,
    target_type: Literal["ASSIGNMENT", "EPISODE", "RECORD"] = "ASSIGNMENT",
) -> AnnotationAtomicActionListOut:
    """查询指定标注对象已关联的原子动作与帧率区间，并检测区间重叠提示。"""
    rows = session.scalars(
        select(AnnotationAtomicActionModel)
        .where(
            AnnotationAtomicActionModel.project_id == scope.project_id,
            AnnotationAtomicActionModel.target_type == target_type,
            AnnotationAtomicActionModel.target_id == target_id,
        )
        .order_by(AnnotationAtomicActionModel.created_at.asc())
    ).all()

    skill_ids = {r.skill_id for r in rows}
    skills_by_id: dict[UUID, AtomicSkillExpertModel] = {}
    if skill_ids:
        skills_by_id = {
            s.id: s
            for s in session.scalars(
                select(AtomicSkillExpertModel).where(AtomicSkillExpertModel.id.in_(skill_ids))
            ).all()
        }

    items: list[AnnotationAtomicActionOut] = []
    overlap_inputs: list[tuple[UUID, str, FpsInterval]] = []
    for row in rows:
        iv = FpsInterval(
            min_fps=row.fps_min,
            max_fps=row.fps_max,
            min_inclusive=bool(row.fps_min_inclusive),
            max_inclusive=bool(row.fps_max_inclusive),
        )
        overlap_inputs.append((row.id, row.action_id, iv))
        skill = skills_by_id.get(row.skill_id)
        match_warning: str | None = None
        if skill is not None:
            expert_iv = FpsInterval(
                min_fps=skill.fps_min,
                max_fps=skill.fps_max,
                min_inclusive=bool(skill.fps_min_inclusive),
                max_inclusive=bool(skill.fps_max_inclusive),
            )
            _, match_warning = match_expert_for_interval(expert_iv, iv)

        items.append(
            AnnotationAtomicActionOut(
                binding_id=row.id,
                project_id=row.project_id,
                target_type=row.target_type,
                target_id=row.target_id,
                skill_id=row.skill_id,
                action_id=row.action_id,
                skill_name=skill.name if skill is not None else row.action_id,
                skill_version=row.skill_version,
                expert_key=skill.expert_key if skill is not None else "unknown",
                fps_interval=FpsIntervalOut(
                    min_fps=iv.min_fps,
                    max_fps=iv.max_fps,
                    min_inclusive=iv.min_inclusive,
                    max_inclusive=iv.max_inclusive,
                    label=iv.format_label(),
                ),
                match_level=row.match_level,
                match_warning=match_warning,
                notes=row.notes,
                created_at=_utc(row.created_at),
                created_by=row.created_by,
            )
        )

    overlaps = detect_interval_overlaps(overlap_inputs)
    return AnnotationAtomicActionListOut(
        total=len(items),
        items=items,
        interval_overlap_warnings=[
            IntervalOverlapWarningOut(
                binding_a_id=w.binding_a_id,
                action_a_id=w.action_a_id,
                binding_b_id=w.binding_b_id,
                action_b_id=w.action_b_id,
                message=w.message,
            )
            for w in overlaps
        ],
    )


@router.post(
    "/annotation-atomic-actions",
    response_model=AnnotationAtomicActionOut,
    status_code=201,
)
def bind_annotation_atomic_action(
    payload: AnnotationAtomicActionCreateIn,
    scope: WriteScope,
    session: DbSession,
) -> AnnotationAtomicActionOut:
    """为标注对象关联原子动作及帧率区间；校验专家启用状态与帧率区间合法性。"""
    target_iv = payload.fps_interval.to_domain()
    skill = session.scalar(
        select(AtomicSkillExpertModel).where(
            AtomicSkillExpertModel.project_id == scope.project_id,
            AtomicSkillExpertModel.id == payload.skill_id,
        )
    )
    if skill is None:
        raise NotFoundError("所选原子技能专家不存在")
    if not skill.enabled:
        raise ValidationFailedError("所选原子技能专家已停用，无法用于新标注")

    expert_iv = FpsInterval(
        min_fps=skill.fps_min,
        max_fps=skill.fps_max,
        min_inclusive=bool(skill.fps_min_inclusive),
        max_inclusive=bool(skill.fps_max_inclusive),
    )
    level, warning = match_expert_for_interval(expert_iv, target_iv)
    if level is FpsMatchLevel.DISJOINT:
        raise ValidationFailedError(warning or "标注帧率区间与所选原子技能专家适用区间无交集")

    now = datetime.now(UTC)
    row = AnnotationAtomicActionModel(
        id=uuid4(),
        project_id=scope.project_id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        skill_id=skill.id,
        action_id=skill.action_id,
        skill_version=skill.version,
        fps_min=target_iv.min_fps,
        fps_max=target_iv.max_fps,
        fps_min_inclusive=target_iv.min_inclusive,
        fps_max_inclusive=target_iv.max_inclusive,
        match_level=level.value,
        notes=payload.notes.strip() if payload.notes else None,
        created_at=now,
        created_by=scope.actor_id,
    )
    session.add(row)
    session.commit()
    session.refresh(row)

    return AnnotationAtomicActionOut(
        binding_id=row.id,
        project_id=row.project_id,
        target_type=row.target_type,
        target_id=row.target_id,
        skill_id=row.skill_id,
        action_id=row.action_id,
        skill_name=skill.name,
        skill_version=row.skill_version,
        expert_key=skill.expert_key,
        fps_interval=FpsIntervalOut(
            min_fps=target_iv.min_fps,
            max_fps=target_iv.max_fps,
            min_inclusive=target_iv.min_inclusive,
            max_inclusive=target_iv.max_inclusive,
            label=target_iv.format_label(),
        ),
        match_level=row.match_level,
        match_warning=warning,
        notes=row.notes,
        created_at=_utc(row.created_at),
        created_by=row.created_by,
    )


@router.delete("/annotation-atomic-actions/{binding_id}", status_code=204)
def delete_annotation_atomic_action(
    binding_id: UUID,
    scope: WriteScope,
    session: DbSession,
) -> None:
    """移除标注对象的原子动作关联。"""
    row = session.scalar(
        select(AnnotationAtomicActionModel).where(
            AnnotationAtomicActionModel.project_id == scope.project_id,
            AnnotationAtomicActionModel.id == binding_id,
        )
    )
    if row is None:
        raise NotFoundError("原子动作关联记录不存在")
    session.delete(row)
    session.commit()
