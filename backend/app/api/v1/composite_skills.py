"""组合原子技能（Composite / Macro Skill Graph）HTTP 路由与一键套用编排。

提供组合技能的 CRUD、有序/并行/恢复步骤编排，以及将组合技能一键展开并绑定到
标注对象（`annotation_atomic_actions`）的端点，支持分层 VLA 与长程任务训练数据生产。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_project_scope, get_write_scope
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.domain.atomic_skills.models import (
    FpsInterval,
    FpsMatchLevel,
    detect_interval_overlaps,
)
from app.domain.identity.models import ProjectScope
from app.infrastructure.db.models.atomic_skills import (
    AnnotationAtomicActionModel,
    AtomicSkillExpertModel,
    CompositeSkillModel,
    CompositeSkillStepModel,
)
from app.infrastructure.db.session import get_session

router = APIRouter(prefix="/projects/{project_id}", tags=["atomic-skills"])

ReadScope = Annotated[ProjectScope, Depends(get_project_scope)]
WriteScope = Annotated[ProjectScope, Depends(get_write_scope)]
SessionDep = Annotated[Session, Depends(get_session)]

ExecutionMode = Literal["SEQ", "PARALLEL", "RECOVERY"]
TargetType = Literal[
    "ASSIGNMENT",
    "EPISODE",
    "RECORD",
    "annotation_record",
    "annotation_submission",
    "episode",
]


class CompositeStepIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    atomic_skill_id: UUID
    execution_mode: ExecutionMode = "SEQ"
    parallel_group: str | None = Field(default=None, max_length=64)
    optional: bool = False
    transition_note: str = Field(default="", max_length=500)


class CompositeStepOut(BaseModel):
    step_id: UUID
    step_order: int
    atomic_skill_id: UUID
    action_id: str
    skill_name: str
    expert_key: str
    fps_min: float
    fps_max: float
    execution_mode: ExecutionMode
    parallel_group: str | None
    optional: bool
    transition_note: str


class CompositeSkillCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    composite_key: str = Field(min_length=2, max_length=128)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    category: str = Field(default="通用任务", max_length=64)
    pre_condition: str = Field(default="", max_length=1000)
    post_condition: str = Field(default="", max_length=1000)
    enabled: bool = True
    extension_config: dict[str, object] = Field(default_factory=dict)
    steps: list[CompositeStepIn] = Field(min_length=1, max_length=50)


class CompositeSkillUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    category: str | None = Field(default=None, max_length=64)
    pre_condition: str | None = Field(default=None, max_length=1000)
    post_condition: str | None = Field(default=None, max_length=1000)
    enabled: bool | None = None
    extension_config: dict[str, object] | None = None
    steps: list[CompositeStepIn] | None = Field(default=None, min_length=1, max_length=50)


class CompositeSkillOut(BaseModel):
    composite_skill_id: UUID
    project_id: UUID
    composite_key: str
    name: str
    description: str
    category: str
    version: int
    enabled: bool
    pre_condition: str
    post_condition: str
    extension_config: dict[str, object]
    step_count: int
    steps: list[CompositeStepOut]
    created_at: datetime
    updated_at: datetime


class CompositeSkillListOut(BaseModel):
    items: list[CompositeSkillOut]


class ApplyCompositeSkillIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: TargetType = "ASSIGNMENT"
    target_id: UUID
    include_optional: bool = True


class ApplyCompositeSkillOut(BaseModel):
    composite_skill_id: UUID
    composite_name: str
    created_count: int
    skipped_count: int
    overlap_warnings: list[str]


def _load_skill_map(
    session: Session, project_id: UUID, skill_ids: set[UUID]
) -> dict[UUID, AtomicSkillExpertModel]:
    if not skill_ids:
        return {}
    rows = session.scalars(
        select(AtomicSkillExpertModel).where(
            AtomicSkillExpertModel.project_id == project_id,
            AtomicSkillExpertModel.id.in_(skill_ids),
        )
    ).all()
    return {row.id: row for row in rows}


def _serialize_composites(
    session: Session, project_id: UUID, models: list[CompositeSkillModel]
) -> list[CompositeSkillOut]:
    if not models:
        return []
    comp_ids = [m.id for m in models]
    step_rows = session.scalars(
        select(CompositeSkillStepModel)
        .where(CompositeSkillStepModel.composite_skill_id.in_(comp_ids))
        .order_by(CompositeSkillStepModel.composite_skill_id, CompositeSkillStepModel.step_order)
    ).all()
    skill_map = _load_skill_map(session, project_id, {s.atomic_skill_id for s in step_rows})

    steps_by_comp: dict[UUID, list[CompositeStepOut]] = {cid: [] for cid in comp_ids}
    for s in step_rows:
        sk = skill_map.get(s.atomic_skill_id)
        if sk is None:
            continue
        steps_by_comp[s.composite_skill_id].append(
            CompositeStepOut(
                step_id=s.id,
                step_order=s.step_order,
                atomic_skill_id=s.atomic_skill_id,
                action_id=sk.action_id,
                skill_name=sk.name,
                expert_key=sk.expert_key,
                fps_min=sk.fps_min,
                fps_max=sk.fps_max,
                execution_mode=s.execution_mode,  # type: ignore[arg-type]
                parallel_group=s.parallel_group,
                optional=s.optional,
                transition_note=s.transition_note,
            )
        )

    result: list[CompositeSkillOut] = []
    for m in models:
        st = steps_by_comp.get(m.id, [])
        result.append(
            CompositeSkillOut(
                composite_skill_id=m.id,
                project_id=m.project_id,
                composite_key=m.composite_key,
                name=m.name,
                description=m.description,
                category=m.category,
                version=m.version,
                enabled=m.enabled,
                pre_condition=m.pre_condition,
                post_condition=m.post_condition,
                extension_config=m.extension_config or {},
                step_count=len(st),
                steps=st,
                created_at=m.created_at,
                updated_at=m.updated_at,
            )
        )
    return result


@router.get(
    "/composite-skills",
    response_model=CompositeSkillListOut,
    summary="查询项目组合原子技能列表",
)
def list_composite_skills(
    scope: ReadScope,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=128)] = None,
    category: Annotated[str | None, Query(max_length=64)] = None,
    enabled: bool | None = None,
) -> CompositeSkillListOut:
    stmt = select(CompositeSkillModel).where(CompositeSkillModel.project_id == scope.project_id)
    if enabled is not None:
        stmt = stmt.where(CompositeSkillModel.enabled == enabled)
    if category:
        stmt = stmt.where(CompositeSkillModel.category == category)
    rows = list(
        session.scalars(
            stmt.order_by(CompositeSkillModel.category, CompositeSkillModel.composite_key)
        ).all()
    )
    if q:
        needle = q.strip().lower()
        rows = [
            r
            for r in rows
            if needle in r.composite_key.lower()
            or needle in r.name.lower()
            or needle in r.description.lower()
            or needle in r.category.lower()
        ]
    return CompositeSkillListOut(items=_serialize_composites(session, scope.project_id, rows))


@router.post(
    "/composite-skills",
    response_model=CompositeSkillOut,
    status_code=status.HTTP_201_CREATED,
    summary="创建组合原子技能（含有序/并行/恢复步骤编排）",
)
def create_composite_skill(
    payload: CompositeSkillCreateIn,
    scope: WriteScope,
    session: SessionDep,
) -> CompositeSkillOut:
    exists = session.scalar(
        select(CompositeSkillModel).where(
            CompositeSkillModel.project_id == scope.project_id,
            CompositeSkillModel.composite_key == payload.composite_key.strip(),
            CompositeSkillModel.version == 1,
        )
    )
    if exists is not None:
        raise ConflictError(f"组合技能键 {payload.composite_key!r} 已存在")

    req_skill_ids = {s.atomic_skill_id for s in payload.steps}
    skill_map = _load_skill_map(session, scope.project_id, req_skill_ids)
    missing = req_skill_ids - set(skill_map.keys())
    if missing:
        raise ValidationFailedError(f"引用的原子技能不存在或不属于当前项目：{len(missing)} 项")

    now = datetime.now(UTC)
    comp = CompositeSkillModel(
        id=uuid4(),
        project_id=scope.project_id,
        composite_key=payload.composite_key.strip(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        category=payload.category.strip() or "通用任务",
        version=1,
        enabled=payload.enabled,
        pre_condition=payload.pre_condition.strip(),
        post_condition=payload.post_condition.strip(),
        extension_config=dict(payload.extension_config),
        created_at=now,
        updated_at=now,
        created_by=scope.actor_id,
        updated_by=scope.actor_id,
    )
    session.add(comp)
    session.flush()

    for idx, step in enumerate(payload.steps, start=1):
        session.add(
            CompositeSkillStepModel(
                id=uuid4(),
                composite_skill_id=comp.id,
                step_order=idx,
                atomic_skill_id=step.atomic_skill_id,
                execution_mode=step.execution_mode,
                parallel_group=step.parallel_group,
                optional=step.optional,
                transition_note=step.transition_note.strip(),
                created_at=now,
            )
        )
    session.commit()
    return _serialize_composites(session, scope.project_id, [comp])[0]


@router.patch(
    "/composite-skills/{composite_skill_id}",
    response_model=CompositeSkillOut,
    summary="更新组合原子技能及其步骤编排",
)
def update_composite_skill(
    composite_skill_id: UUID,
    payload: CompositeSkillUpdateIn,
    scope: WriteScope,
    session: SessionDep,
) -> CompositeSkillOut:
    comp = session.scalar(
        select(CompositeSkillModel).where(
            CompositeSkillModel.project_id == scope.project_id,
            CompositeSkillModel.id == composite_skill_id,
        )
    )
    if comp is None:
        raise NotFoundError("组合技能不存在")

    now = datetime.now(UTC)
    if payload.name is not None:
        comp.name = payload.name.strip()
    if payload.description is not None:
        comp.description = payload.description.strip()
    if payload.category is not None:
        comp.category = payload.category.strip() or "通用任务"
    if payload.pre_condition is not None:
        comp.pre_condition = payload.pre_condition.strip()
    if payload.post_condition is not None:
        comp.post_condition = payload.post_condition.strip()
    if payload.enabled is not None:
        comp.enabled = payload.enabled
    if payload.extension_config is not None:
        comp.extension_config = dict(payload.extension_config)

    if payload.steps is not None:
        req_skill_ids = {s.atomic_skill_id for s in payload.steps}
        skill_map = _load_skill_map(session, scope.project_id, req_skill_ids)
        if len(skill_map) != len(req_skill_ids):
            raise ValidationFailedError("引用的原子技能不存在或不属于当前项目")
        session.execute(
            delete(CompositeSkillStepModel).where(
                CompositeSkillStepModel.composite_skill_id == comp.id
            )
        )
        for idx, step in enumerate(payload.steps, start=1):
            session.add(
                CompositeSkillStepModel(
                    id=uuid4(),
                    composite_skill_id=comp.id,
                    step_order=idx,
                    atomic_skill_id=step.atomic_skill_id,
                    execution_mode=step.execution_mode,
                    parallel_group=step.parallel_group,
                    optional=step.optional,
                    transition_note=step.transition_note.strip(),
                    created_at=now,
                )
            )

    comp.updated_at = now
    comp.updated_by = scope.actor_id
    session.commit()
    return _serialize_composites(session, scope.project_id, [comp])[0]


@router.delete(
    "/composite-skills/{composite_skill_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除组合原子技能",
)
def delete_composite_skill(
    composite_skill_id: UUID,
    scope: WriteScope,
    session: SessionDep,
) -> None:
    comp = session.scalar(
        select(CompositeSkillModel).where(
            CompositeSkillModel.project_id == scope.project_id,
            CompositeSkillModel.id == composite_skill_id,
        )
    )
    if comp is None:
        raise NotFoundError("组合技能不存在")
    session.delete(comp)
    session.commit()


@router.post(
    "/composite-skills/{composite_skill_id}/apply",
    response_model=ApplyCompositeSkillOut,
    summary="将组合技能一键展开并绑定至标注对象",
)
def apply_composite_skill_to_target(
    composite_skill_id: UUID,
    payload: ApplyCompositeSkillIn,
    scope: WriteScope,
    session: SessionDep,
) -> ApplyCompositeSkillOut:
    comp = session.scalar(
        select(CompositeSkillModel).where(
            CompositeSkillModel.project_id == scope.project_id,
            CompositeSkillModel.id == composite_skill_id,
        )
    )
    if comp is None:
        raise NotFoundError("组合技能不存在")
    if not comp.enabled:
        raise ValidationFailedError("该组合技能已停用，无法套用到标注对象")

    steps = list(
        session.scalars(
            select(CompositeSkillStepModel)
            .where(CompositeSkillStepModel.composite_skill_id == comp.id)
            .order_by(CompositeSkillStepModel.step_order)
        ).all()
    )
    if not payload.include_optional:
        steps = [s for s in steps if not s.optional]

    skill_map = _load_skill_map(session, scope.project_id, {s.atomic_skill_id for s in steps})
    existing_rows = list(
        session.scalars(
            select(AnnotationAtomicActionModel).where(
                AnnotationAtomicActionModel.project_id == scope.project_id,
                AnnotationAtomicActionModel.target_type == payload.target_type,
                AnnotationAtomicActionModel.target_id == payload.target_id,
            )
        ).all()
    )
    existing_skill_ids = {row.skill_id for row in existing_rows}

    now = datetime.now(UTC)
    created_count = 0
    skipped_count = 0
    for step in steps:
        sk = skill_map.get(step.atomic_skill_id)
        if sk is None or sk.id in existing_skill_ids:
            skipped_count += 1
            continue
        note = f"[组合技能: {comp.name} #{step.step_order} ({step.execution_mode})]"
        if step.transition_note:
            note = f"{note} {step.transition_note}"
        row = AnnotationAtomicActionModel(
            id=uuid4(),
            project_id=scope.project_id,
            target_type=payload.target_type,
            target_id=payload.target_id,
            skill_id=sk.id,
            action_id=sk.action_id,
            skill_version=sk.version,
            fps_min=sk.fps_min,
            fps_max=sk.fps_max,
            fps_min_inclusive=sk.fps_min_inclusive,
            fps_max_inclusive=sk.fps_max_inclusive,
            match_level=FpsMatchLevel.EXACT_COVER.value,
            notes=note,
            created_at=now,
            created_by=scope.actor_id,
        )
        session.add(row)
        existing_rows.append(row)
        existing_skill_ids.add(sk.id)
        created_count += 1

    session.commit()

    overlap_items = [
        (
            r.id,
            r.action_id,
            FpsInterval(
                min_fps=r.fps_min,
                max_fps=r.fps_max,
                min_inclusive=r.fps_min_inclusive,
                max_inclusive=r.fps_max_inclusive,
            ),
        )
        for r in existing_rows
    ]
    warnings = [w.message for w in detect_interval_overlaps(overlap_items)]
    return ApplyCompositeSkillOut(
        composite_skill_id=comp.id,
        composite_name=comp.name,
        created_count=created_count,
        skipped_count=skipped_count,
        overlap_warnings=warnings,
    )
