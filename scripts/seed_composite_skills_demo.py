#!/usr/bin/env python3
"""幂等灌入 12 个高频具身智能组合原子技能模板（Composite / Macro Skills）。

前置依赖：项目内已通过 seed_atomic_skills_taxonomy.py 灌入 120+ 原子技能。
用法：
  cd backend && PYTHONPATH=.:../data-platform .venv/bin/python \\
    ../scripts/seed_composite_skills_demo.py
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.infrastructure.db.models.atomic_skills import (
    AtomicSkillExpertModel,
    CompositeSkillModel,
    CompositeSkillStepModel,
)
from app.infrastructure.db.models.identity import User
from app.infrastructure.db.session import get_session_factory
from sqlalchemy import select

DEFAULT_PROJECT_ID = UUID("5885d2ff-a1b1-4d31-ac46-772284ddd3f9")
DEFAULT_ADMIN_EMAIL = "admin@ddp.local"

# steps: [(action_id, mode, parallel_group, optional, note)]
COMPOSITE_TEMPLATES = [
    (
        "pick_and_place_standard",
        "标准抓取与精准放置",
        "通用抓取",
        "最基础的四段式刚体抓放组合，覆盖接近、抓取、搬运、放置与回撤",
        "目标刚体位于桌面可视工作区内",
        "目标刚体平稳放置于目标点且机械臂安全回撤",
        [
            ("approach_object", "SEQ", None, False, "移动至目标上方预抓取点"),
            ("grasp_top_down", "SEQ", None, False, "垂直闭合夹爪并确认夹持力"),
            ("lift_vertically", "SEQ", None, False, "垂直抬离桌面避免拖擦"),
            ("transport_object", "SEQ", None, False, "无碰撞运送至目标区上方"),
            ("place_on_surface", "SEQ", None, False, "接触力卸载并释放"),
            ("retreat_from_object", "SEQ", None, False, "抬升回安全位"),
        ],
    ),
    (
        "open_drawer_and_retrieve",
        "开抽屉取物并关闭",
        "铰接体长程",
        "典型家居多步铰接体任务：拉抽屉→取物→关抽屉闭环",
        "抽屉关闭，目标物品位于抽屉内部",
        "目标物品取出置桌面，抽屉已推关到位",
        [
            ("grasp_handle", "SEQ", None, False, "对准并握紧抽屉把手"),
            ("open_drawer", "SEQ", None, False, "沿导轨直线拉出至可见深度"),
            ("grasp_top_down", "SEQ", None, False, "抓取抽屉内部目标物"),
            ("place_on_surface", "SEQ", None, False, "将目标物放至台面"),
            ("close_drawer", "SEQ", None, False, "推关抽屉至完全闭合"),
        ],
    ),
    (
        "open_bottle_and_pour",
        "双臂拧盖并平稳倒水",
        "双手与餐饮",
        "结合双臂并行稳固与旋拧、倾倒与复原的典型双臂长程任务",
        "带盖水瓶与空杯均直立于台面",
        "杯中倒入目标水量且瓶盖重新拧紧",
        [
            ("bimanual_hold_and_operate", "PARALLEL", "g_unscrew", False, "左臂稳固瓶身防打滑"),
            ("unscrew_cap", "PARALLEL", "g_unscrew", False, "右臂逆时针旋开瓶盖"),
            ("bimanual_pour_steady", "SEQ", None, False, "双手协同倾倒控流"),
            ("screw_cap", "SEQ", None, True, "倒完后顺时针拧紧瓶盖"),
        ],
    ),
    (
        "make_pour_over_coffee",
        "手冲咖啡全流程",
        "双手与餐饮",
        "覆盖舀粉、注水、搅拌与终态核验的复合餐饮服务任务",
        "滤杯、咖啡粉罐、手冲壶与咖啡杯就位",
        "完成冲泡萃取并安全归位器具",
        [
            ("lift_lid", "SEQ", None, False, "掀开咖啡粉罐盖"),
            ("scoop_granular", "SEQ", None, False, "定量舀取咖啡粉倒入滤杯"),
            ("grasp_handle", "SEQ", None, False, "握持手冲壶手柄"),
            ("pour_slow_precision", "SEQ", None, False, "细流画圈精准注水"),
            ("stir_in_vessel", "SEQ", None, True, "轻柔搅拌均匀萃取"),
            ("verify_task_completion", "SEQ", None, False, "视觉核验液位与归位"),
        ],
    ),
    (
        "fold_towel_bimanual",
        "双臂展平与对折毛巾",
        "柔性织物",
        "处理柔性物体变形状态的标准双臂叠布组合技能",
        "揉皱毛巾位于桌面操作区",
        "毛巾平整对折并摆放整齐",
        [
            ("grasp_cloth_corner", "SEQ", None, False, "识别并捏起毛巾角点"),
            ("bimanual_spread_sheet", "SEQ", None, False, "双臂同步拉展铺平"),
            ("flatten_cloth", "SEQ", None, False, "展平四边轮廓"),
            ("smooth_wrinkles", "SEQ", None, False, "抚平表面褶皱"),
            ("fold_cloth_half", "SEQ", None, False, "对折叠合整齐"),
        ],
    ),
    (
        "clean_table_spill",
        "桌面污渍喷洒与擦拭清理",
        "家居清洁",
        "喷洒清洁剂、擦拭污渍、聚拢碎屑与终态核验的清洁闭环",
        "桌面存在液态污渍或食物碎屑",
        "桌面干净无残留污渍",
        [
            ("spray_liquid", "SEQ", None, False, "对准污渍区喷洒清洁液"),
            ("wipe_spill", "SEQ", None, False, "持抹布往复擦净水渍"),
            ("sweep_cluster", "SEQ", None, True, "聚拢边缘残留碎屑"),
            ("verify_task_completion", "SEQ", None, False, "多视角核验洁净度"),
        ],
    ),
    (
        "plug_usb_bimanual",
        "双臂稳固与高精度插接 USB",
        "精密装配",
        "高帧率视觉伺服+双臂协同插拔，适合 30–60 fps 精细策略训练",
        "设备与数据线位于工位桌面",
        "USB 接头完全插合到位",
        [
            ("bimanual_hold_and_operate", "PARALLEL", "g_usb", False, "辅助臂按稳设备防止滑移"),
            ("visual_servo_align", "PARALLEL", "g_usb", False, "腕部相机闭环精对准接口"),
            ("plug_usb_cable", "SEQ", None, False, "沿插槽轴向顺应推入"),
            ("jam_dither_release", "RECOVERY", None, True, "遇插口卡滞微幅抖动脱困"),
        ],
    ),
    (
        "robust_grasp_with_recovery",
        "带异常恢复的鲁棒抓取",
        "异常恢复",
        "显式包含抓空重抓、滑移补抓与碰撞回退的闭环鲁棒策略组合",
        "杂乱料框中存在紧挨或易滑目标",
        "成功抓取并安全转移目标，异常自动恢复",
        [
            ("poke_separate", "SEQ", None, True, "拨离紧贴物体创造抓点"),
            ("grasp_top_down", "SEQ", None, False, "执行主抓取动作"),
            ("reattempt_grasp_after_miss", "RECOVERY", None, True, "检测抓空自动重估并二次抓取"),
            ("slip_recovery_regrip", "RECOVERY", None, True, "抬升中检测滑移瞬时补抓"),
            ("collision_compliant_backoff", "RECOVERY", None, True, "异常碰撞立即卸力回退"),
            ("place_in_container", "SEQ", None, False, "放入目标收纳框"),
        ],
    ),
    (
        "wash_dishes_workflow",
        "水龙头冲洗与海绵刷洗餐具",
        "家居清洁",
        "厨房水槽长程任务：开水龙头→挤洗洁精→刷洗→关水→沥干",
        "待洗餐具置于水槽内",
        "餐具刷洗干净并关水归位",
        [
            ("operate_faucet_lever", "SEQ", None, False, "开启水龙头调节水流"),
            ("press_pump_dispenser", "SEQ", None, False, "按压洗洁精泵头"),
            ("use_sponge_scrub", "SEQ", None, False, "持海绵画圈刷洗碗盘"),
            ("place_in_container", "SEQ", None, False, "置入沥水篮"),
            ("operate_faucet_lever", "SEQ", None, False, "关闭水龙头"),
        ],
    ),
    (
        "pack_express_box",
        "双手折盒、装箱与贴标",
        "工业物流",
        "电商仓储全流程组合技能：折纸盒→装货→封扣→贴运单",
        "扁平纸箱、待发商品与标签纸就位",
        "完成装箱封口与规范贴标",
        [
            ("bimanual_fold_box", "SEQ", None, False, "双臂折叠成型纸盒"),
            ("grasp_top_down", "SEQ", None, False, "拾取待发商品"),
            ("place_in_container", "SEQ", None, False, "平稳放入纸盒内"),
            ("snap_fit_clip", "SEQ", None, False, "折合盒盖并扣紧锁舌"),
            ("peel_and_stick_label", "SEQ", None, False, "揭取并平整粘贴面单"),
        ],
    ),
    (
        "heat_food_in_microwave",
        "微波炉开门放物启动加热",
        "家电交互",
        "典型 RoboCasa 厨房长程基准任务：开门→放餐盒→关门→按键启动",
        "微波炉关闭，餐盒位于台面",
        "餐盒置入炉内、门已闭合且加热已启动",
        [
            ("open_hinged_door", "SEQ", None, False, "顺应门轴拉开微波炉门"),
            ("grasp_rim", "SEQ", None, False, "夹持餐盒边缘抬起"),
            ("place_in_container", "SEQ", None, False, "平稳放入炉内转盘中央"),
            ("close_hinged_door", "SEQ", None, False, "推合炉门确认锁紧"),
            ("press_button", "SEQ", None, False, "按压启动加热按键"),
        ],
    ),
    (
        "sort_and_bag_groceries",
        "双臂扫码与撑袋装物",
        "零售服务",
        "零售收银打包组合：扫码枪扫描→一手撑袋一手装入→扎口",
        "商品与购物袋位于收银台",
        "商品全部扫码装袋并收口便于提走",
        [
            ("use_scanner_aim", "SEQ", None, False, "对准条码完成扫描"),
            ("open_plastic_bag", "SEQ", None, False, "双臂搓开并撑开购物袋口"),
            ("bimanual_bag_and_fill", "SEQ", None, False, "一手撑袋一手装入商品"),
            ("seal_bag_mouth", "SEQ", None, True, "收拢袋口整理提手"),
        ],
    ),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="幂等灌入 12 个具身组合原子技能模板")
    parser.add_argument("--project-id", type=UUID, default=DEFAULT_PROJECT_ID)
    parser.add_argument("--admin-email", default=DEFAULT_ADMIN_EMAIL)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    now = datetime.now(UTC)
    with get_session_factory()() as session:
        user = session.scalar(select(User).where(User.email == args.admin_email))
        if user is None:
            raise RuntimeError(f"未找到账号 {args.admin_email}")

        all_skills = session.scalars(
            select(AtomicSkillExpertModel).where(
                AtomicSkillExpertModel.project_id == args.project_id
            )
        ).all()
        by_action = {s.action_id: s for s in all_skills}

        created = 0
        skipped = 0
        for comp_key, name, cat, desc, pre_c, post_c, steps in COMPOSITE_TEMPLATES:
            exists = session.scalar(
                select(CompositeSkillModel).where(
                    CompositeSkillModel.project_id == args.project_id,
                    CompositeSkillModel.composite_key == comp_key,
                    CompositeSkillModel.version == 1,
                )
            )
            if exists is not None:
                skipped += 1
                continue

            missing = [act for act, *_ in steps if act not in by_action]
            if missing:
                raise RuntimeError(f"组合技能 {comp_key} 缺少前置原子技能: {missing}")

            comp = CompositeSkillModel(
                id=uuid4(),
                project_id=args.project_id,
                composite_key=comp_key,
                name=name,
                description=desc,
                category=cat,
                version=1,
                enabled=True,
                pre_condition=pre_c,
                post_condition=post_c,
                extension_config={
                    "skill_level": "composite",
                    "training_paradigm": "hierarchical_vla",
                },
                created_at=now,
                updated_at=now,
                created_by=user.id,
                updated_by=user.id,
            )
            session.add(comp)
            session.flush()

            for idx, (act_id, mode, pgroup, opt, note) in enumerate(steps, start=1):
                session.add(
                    CompositeSkillStepModel(
                        id=uuid4(),
                        composite_skill_id=comp.id,
                        step_order=idx,
                        atomic_skill_id=by_action[act_id].id,
                        execution_mode=mode,
                        parallel_group=pgroup,
                        optional=opt,
                        transition_note=note,
                        created_at=now,
                    )
                )
            created += 1

        session.commit()
        total = session.query(CompositeSkillModel).filter(
            CompositeSkillModel.project_id == args.project_id
        ).count()
        print(f"组合技能模板灌入完成：新增 {created} 条，跳过 {skipped} 条，当前共 {total} 条。")


if __name__ == "__main__":
    main()
