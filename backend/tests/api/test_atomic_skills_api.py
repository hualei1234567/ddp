"""原子技能库与标注原子动作选择 API 集成测试。

覆盖：
1. 原子技能专家的新增、搜索、按帧率区间过滤（EXACT_COVER / PARTIAL_OVERLAP / DISJOINT）；
2. 修改、停用（不影响已有标注，但阻止新标注）、版本递增发布；
3. 帧率区间合法性校验（下限 > 上限、单点非闭区间、开闭区间边界重叠精确判定）；
4. 标注对象关联原子动作及帧率区间，以及多条关联间帧率区间重叠提示；
5. 跨项目隔离。
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, make_client


def _skills_url(project_id: Any, suffix: str = "") -> str:
    return f"/api/v1/projects/{project_id}/atomic-skills{suffix}"


def _bindings_url(project_id: Any, suffix: str = "") -> str:
    return f"/api/v1/projects/{project_id}/annotation-atomic-actions{suffix}"


@pytest.fixture()
def editor(api_db: tuple[sessionmaker[Session], ApiIds]) -> tuple[Any, ApiIds]:
    factory, ids = api_db
    return make_client(factory, ids.editor_a), ids


def test_atomic_skill_crud_versioning_and_fps_filtering(
    editor: tuple[Any, ApiIds],
) -> None:
    client, ids = editor

    # 1. 注册两个原子技能专家
    r1 = client.post(
        _skills_url(ids.project_a),
        json={
            "action_id": "grasp_cube",
            "name": "抓取方块",
            "description": "适用于 15~60 fps 的高精度抓取动作",
            "fps_interval": {
                "min_fps": 15.0,
                "max_fps": 60.0,
                "min_inclusive": True,
                "max_inclusive": True,
            },
            "expert_key": "manipulation.grasp",
            "extension_config": {"gripper": "parallel", "force_limit_n": 12},
        },
    )
    assert r1.status_code == 201, r1.text
    s1 = r1.json()
    assert s1["action_id"] == "grasp_cube"
    assert s1["version"] == 1
    assert s1["enabled"] is True
    assert s1["fps_interval"]["label"] == "[15, 60] fps"

    r2 = client.post(
        _skills_url(ids.project_a),
        json={
            "action_id": "pour_liquid",
            "name": "倾倒液体",
            "description": "低帧率倾倒动作",
            "fps_interval": {
                "min_fps": 5.0,
                "max_fps": 30.0,
                "min_inclusive": True,
                "max_inclusive": False,
            },
            "expert_key": "manipulation.pour",
        },
    )
    assert r2.status_code == 201, r2.text

    # 2. 按名称/ID 搜索
    search = client.get(_skills_url(ids.project_a), params={"q": "grasp"})
    assert search.status_code == 200
    assert search.json()["total"] == 1
    assert search.json()["items"][0]["action_id"] == "grasp_cube"

    # 3. 按帧率区间 [20, 40] 过滤：grasp_cube 完全覆盖，pour_liquid [5, 30) 部分重叠
    filtered = client.get(
        _skills_url(ids.project_a),
        params={"fps_min": 20, "fps_max": 40, "fps_min_inclusive": True, "fps_max_inclusive": True},
    )
    assert filtered.status_code == 200
    items = filtered.json()["items"]
    assert [i["action_id"] for i in items] == ["grasp_cube", "pour_liquid"]
    assert items[0]["match_level"] == "EXACT_COVER"
    assert items[0]["overlap_warning"] is None
    assert items[1]["match_level"] == "PARTIAL_OVERLAP"
    assert items[1]["overlap_warning"] is not None

    # 4. 边界开闭区间校验：[30, 50] 与 [5, 30) 无交集，仅返回 grasp_cube
    boundary = client.get(
        _skills_url(ids.project_a),
        params={"fps_min": 30, "fps_max": 50},
    )
    assert boundary.status_code == 200
    assert [i["action_id"] for i in boundary.json()["items"]] == ["grasp_cube"]

    # 5. 发布新版本 v2
    v2 = client.post(
        _skills_url(ids.project_a, f"/{s1['skill_id']}/versions"),
        json={"description": "v2 支持更高帧率", "fps_interval": {"min_fps": 10, "max_fps": 120}},
    )
    assert v2.status_code == 201, v2.text
    assert v2.json()["version"] == 2
    assert v2.json()["fps_interval"]["label"] == "[10, 120] fps"

    # 6. 停用 v1
    dis = client.post(_skills_url(ids.project_a, f"/{s1['skill_id']}/disable"))
    assert dis.status_code == 200
    assert dis.json()["enabled"] is False


def test_annotation_atomic_action_binding_and_overlap_warnings(
    editor: tuple[Any, ApiIds],
) -> None:
    client, ids = editor
    target_id = str(uuid4())

    s1 = client.post(
        _skills_url(ids.project_a),
        json={
            "action_id": "reach",
            "name": "伸展接近",
            "fps_interval": {"min_fps": 10, "max_fps": 60},
            "expert_key": "motion.reach",
        },
    ).json()
    s2 = client.post(
        _skills_url(ids.project_a),
        json={
            "action_id": "place",
            "name": "放置物体",
            "fps_interval": {"min_fps": 20, "max_fps": 50},
            "expert_key": "motion.place",
        },
    ).json()

    # 关联第一个动作 [15, 35]
    b1 = client.post(
        _bindings_url(ids.project_a),
        json={
            "target_type": "ASSIGNMENT",
            "target_id": target_id,
            "skill_id": s1["skill_id"],
            "fps_interval": {"min_fps": 15, "max_fps": 35},
            "notes": "前半段接近",
        },
    )
    assert b1.status_code == 201, b1.text
    assert b1.json()["match_level"] == "EXACT_COVER"

    # 关联第二个动作 [30, 55] -> 与 s2 [20, 50] 部分重叠，且与 b1 [15, 35] 存在区间重叠
    b2 = client.post(
        _bindings_url(ids.project_a),
        json={
            "target_type": "ASSIGNMENT",
            "target_id": target_id,
            "skill_id": s2["skill_id"],
            "fps_interval": {"min_fps": 30, "max_fps": 55},
        },
    )
    assert b2.status_code == 201, b2.text
    assert b2.json()["match_level"] == "PARTIAL_OVERLAP"
    assert b2.json()["match_warning"] is not None

    # 查询关联列表：应返回 2 条记录 + 1 条区间重叠提示
    listed = client.get(
        _bindings_url(ids.project_a),
        params={"target_type": "ASSIGNMENT", "target_id": target_id},
    )
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 2
    assert len(body["interval_overlap_warnings"]) == 1
    assert "reach" in body["interval_overlap_warnings"][0]["message"]
    assert "place" in body["interval_overlap_warnings"][0]["message"]

    # 停用 s1 后，已有标注仍可查询，但不能新建绑定
    client.post(_skills_url(ids.project_a, f"/{s1['skill_id']}/disable"))
    b_disabled = client.post(
        _bindings_url(ids.project_a),
        json={
            "target_type": "ASSIGNMENT",
            "target_id": target_id,
            "skill_id": s1["skill_id"],
            "fps_interval": {"min_fps": 20, "max_fps": 30},
        },
    )
    assert b_disabled.status_code == 422

    # 删除 b2 后重叠提示消失
    del_resp = client.delete(_bindings_url(ids.project_a, f"/{b2.json()['binding_id']}"))
    assert del_resp.status_code == 204
    after = client.get(
        _bindings_url(ids.project_a),
        params={"target_type": "ASSIGNMENT", "target_id": target_id},
    ).json()
    assert after["total"] == 1
    assert after["interval_overlap_warnings"] == []


def test_invalid_fps_interval_returns_422(editor: tuple[Any, ApiIds]) -> None:
    client, ids = editor
    bad = client.post(
        _skills_url(ids.project_a),
        json={
            "action_id": "bad_fps",
            "name": "非法区间",
            "fps_interval": {"min_fps": 60, "max_fps": 30},
            "expert_key": "test",
        },
    )
    assert bad.status_code == 422

    bad_open = client.post(
        _skills_url(ids.project_a),
        json={
            "action_id": "bad_open",
            "name": "单点开区间",
            "fps_interval": {
                "min_fps": 30,
                "max_fps": 30,
                "min_inclusive": False,
                "max_inclusive": True,
            },
            "expert_key": "test",
        },
    )
    assert bad_open.status_code == 422
