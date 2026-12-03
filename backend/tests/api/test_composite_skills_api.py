"""组合原子技能（Composite Skill Graph）API 与一键套用集成测试。"""

from __future__ import annotations

from uuid import uuid4

from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, make_client


def _create_atomic(client, project_id, action_id: str, name: str, fmin: float, fmax: float) -> str:
    resp = client.post(
        f"/api/v1/projects/{project_id}/atomic-skills",
        json={
            "action_id": action_id,
            "name": name,
            "description": f"{name} 描述",
            "fps_interval": {"min_fps": fmin, "max_fps": fmax},
            "expert_key": "manipulation.grasp",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["skill_id"]


def test_composite_skill_crud_and_apply_closed_loop(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    factory, ids = api_db
    client = make_client(factory, ids.editor_a)

    s1 = _create_atomic(client, ids.project_a, "approach_obj", "接近目标", 10.0, 50.0)
    s2 = _create_atomic(client, ids.project_a, "grasp_obj", "抓取目标", 15.0, 60.0)
    s3 = _create_atomic(client, ids.project_a, "place_obj", "放置目标", 15.0, 45.0)

    # 1. 创建组合技能（含串行与恢复步骤）
    create_resp = client.post(
        f"/api/v1/projects/{ids.project_a}/composite-skills",
        json={
            "composite_key": "pick_and_place_macro",
            "name": "标准抓取放置组合",
            "description": "接近->抓取->放置三段式长程组合技能",
            "category": "通用抓取",
            "pre_condition": "目标物体位于桌面可见区域",
            "post_condition": "目标物体稳定置于目标区域",
            "steps": [
                {"atomic_skill_id": s1, "execution_mode": "SEQ", "transition_note": "对齐预抓取位"},
                {"atomic_skill_id": s2, "execution_mode": "SEQ", "transition_note": "夹爪受力确认"},
                {"atomic_skill_id": s3, "execution_mode": "RECOVERY", "optional": True},
            ],
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    comp = create_resp.json()
    comp_id = comp["composite_skill_id"]
    assert comp["step_count"] == 3
    assert [st["action_id"] for st in comp["steps"]] == ["approach_obj", "grasp_obj", "place_obj"]

    # 2. 列表检索
    list_resp = client.get(
        f"/api/v1/projects/{ids.project_a}/composite-skills",
        params={"q": "抓取放置"},
    )
    assert list_resp.status_code == 200
    assert len(list_resp.json()["items"]) == 1

    # 3. 跨项目隔离
    forbidden = client.get(f"/api/v1/projects/{ids.project_b}/composite-skills")
    assert forbidden.status_code in {403, 404}

    # 4. 一键套用到标注对象（首次套用新增 3 条，二次套用防重复跳过 3 条）
    target_id = str(uuid4())
    apply_1 = client.post(
        f"/api/v1/projects/{ids.project_a}/composite-skills/{comp_id}/apply",
        json={"target_type": "annotation_record", "target_id": target_id},
    )
    assert apply_1.status_code == 200, apply_1.text
    body1 = apply_1.json()
    assert body1["created_count"] == 3
    assert body1["skipped_count"] == 0
    assert len(body1["overlap_warnings"]) >= 1

    apply_2 = client.post(
        f"/api/v1/projects/{ids.project_a}/composite-skills/{comp_id}/apply",
        json={"target_type": "annotation_record", "target_id": target_id},
    )
    assert apply_2.status_code == 200
    assert apply_2.json()["created_count"] == 0
    assert apply_2.json()["skipped_count"] == 3

    # 5. 更新并删除
    patch_resp = client.patch(
        f"/api/v1/projects/{ids.project_a}/composite-skills/{comp_id}",
        json={"name": "标准抓取放置组合 v2", "enabled": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["enabled"] is False

    del_resp = client.delete(f"/api/v1/projects/{ids.project_a}/composite-skills/{comp_id}")
    assert del_resp.status_code == 204
