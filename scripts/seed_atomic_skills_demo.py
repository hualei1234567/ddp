#!/usr/bin/env python3
"""幂等灌入原子技能库与标注工作台端到端演示数据。

用法（在 ddp-api 容器内执行，或设置 DDP_DATABASE_URL 后在本机执行）：
  docker exec -i ddp-api python /app/scripts/seed_atomic_skills_demo.py
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select

from app.infrastructure.db.models.atomic_skills import (
    AtomicSkillExpertModel,
)
from app.infrastructure.db.models.identity import ProjectMember, User
from app.infrastructure.db.session import get_session_factory

DEFAULT_PROJECT_ID = UUID("5885d2ff-a1b1-4d31-ac46-772284ddd3f9")
DEFAULT_ADMIN_EMAIL = "admin@ddp.local"

DEMO_SKILLS = [
    (
        "grasp_cube",
        "抓取方块",
        "适用于 15~60 fps 的高精度平行夹爪抓取动作",
        15.0,
        60.0,
        True,
        True,
        "manipulation.grasp",
        {"gripper": "parallel", "force_limit_n": 12},
    ),
    (
        "pour_liquid",
        "倾倒液体",
        "适用于低中帧率的稳定液体倾倒动作",
        5.0,
        30.0,
        True,
        False,
        "manipulation.pour",
        {"max_tilt_deg": 110},
    ),
    (
        "open_drawer",
        "拉开抽屉",
        "适用于 10~50 fps 的铰链/滑轨拉拽动作",
        10.0,
        50.0,
        True,
        True,
        "manipulation.articulated",
        {"axis": "linear_x"},
    ),
    (
        "place_object",
        "放置物体",
        "适用于 20~45 fps 的精准释放与回撤动作",
        20.0,
        45.0,
        True,
        True,
        "manipulation.place",
        {"release_delay_ms": 80},
    ),
]


def main() -> None:
    now = datetime.now(UTC)
    with get_session_factory()() as session:
        user = session.scalar(select(User).where(User.email == DEFAULT_ADMIN_EMAIL))
        if user is None:
            raise RuntimeError(f"未找到账号 {DEFAULT_ADMIN_EMAIL}，请先创建或初始化管理员账号")

        member = session.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == DEFAULT_PROJECT_ID,
                ProjectMember.user_id == user.id,
            )
        )
        if member is None:
            session.add(
                ProjectMember(
                    project_id=DEFAULT_PROJECT_ID,
                    user_id=user.id,
                    role="owner",
                    created_at=now,
                )
            )

        created = 0
        for action_id, name, desc, fmin, fmax, min_inc, max_inc, expert, cfg in DEMO_SKILLS:
            exists = session.scalar(
                select(AtomicSkillExpertModel).where(
                    AtomicSkillExpertModel.project_id == DEFAULT_PROJECT_ID,
                    AtomicSkillExpertModel.action_id == action_id,
                    AtomicSkillExpertModel.version == 1,
                )
            )
            if exists is None:
                session.add(
                    AtomicSkillExpertModel(
                        id=uuid4(),
                        project_id=DEFAULT_PROJECT_ID,
                        action_id=action_id,
                        name=name,
                        description=desc,
                        fps_min=fmin,
                        fps_max=fmax,
                        fps_min_inclusive=min_inc,
                        fps_max_inclusive=max_inc,
                        expert_key=expert,
                        version=1,
                        enabled=True,
                        extension_config=cfg,
                        created_at=now,
                        updated_at=now,
                        created_by=user.id,
                        updated_by=user.id,
                    )
                )
                created += 1
        session.commit()
        print(f"原子技能库幂等同步完成：新增 {created} 条，共 {len(DEMO_SKILLS)} 条演示专家。")


if __name__ == "__main__":
    main()
