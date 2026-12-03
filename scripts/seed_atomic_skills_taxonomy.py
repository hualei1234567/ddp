#!/usr/bin/env python3
# ruff: noqa: E501
"""幂等灌入 120+ 具身智能标准原子技能库（源自 OXE / AgiBot World / RoboCasa / BridgeData V2 / DROID / CALVIN / RLBench / Ego4D）。

用法：
  cd backend && PYTHONPATH=../data-platform .venv/bin/python ../scripts/seed_atomic_skills_taxonomy.py
  或指定项目：
  cd backend && PYTHONPATH=../data-platform .venv/bin/python ../scripts/seed_atomic_skills_taxonomy.py --project-id <UUID>
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.infrastructure.db.models.atomic_skills import AtomicSkillExpertModel
from app.infrastructure.db.models.identity import ProjectMember, User
from app.infrastructure.db.session import get_session_factory
from sqlalchemy import select

DEFAULT_PROJECT_ID = UUID("5885d2ff-a1b1-4d31-ac46-772284ddd3f9")
DEFAULT_ADMIN_EMAIL = "admin@ddp.local"

# (action_id, name, description, fps_min, fps_max, expert_key, category, benchmarks, embodiment, contact_rich, composable_into)
ATOMIC_SKILL_TAXONOMY: list[tuple[str, str, str, float, float, str, str, list[str], str, bool, list[str]]] = [
    # 1. 基础移动、接近与视觉定位 (10)
    ("approach_object", "接近目标物体", "末端执行器从安全位平滑逼近目标预抓取位姿", 10.0, 50.0, "transit.approach", "移动与定位", ["OXE", "BridgeData V2", "DROID"], "single_arm", False, ["pick_and_place", "open_drawer_and_pick"]),
    ("retreat_from_object", "安全回撤", "完成接触操作后沿安全方向撤离避免碰撞", 10.0, 50.0, "transit.retreat", "移动与定位", ["OXE", "BridgeData V2"], "single_arm", False, ["pick_and_place", "clean_table"]),
    ("move_to_pregrasp", "移动至预抓取位", "根据视觉估计位姿规划无碰撞预抓取停靠点", 10.0, 60.0, "transit.pregrasp", "移动与定位", ["DROID", "RLBench"], "single_arm", False, ["pick_and_place", "insert_peg"]),
    ("visual_servo_align", "视觉伺服精对准", "基于腕部相机闭环微调末端与目标的相对位姿", 20.0, 60.0, "transit.visual_servo", "移动与定位", ["AgiBot World", "ALOHA"], "single_arm", False, ["insert_usb", "thread_needle"]),
    ("transport_object", "搬运物体", "保持抓握稳定将物体沿无碰撞轨迹运送至目标区域", 10.0, 40.0, "transit.transport", "移动与定位", ["OXE", "RoboCasa"], "single_arm", True, ["pick_and_place", "serve_dish"]),
    ("reorient_wrist", "手腕姿态重定位", "在保持抓握状态下调整物体朝向以满足放置或装配约束", 15.0, 50.0, "transit.reorient", "移动与定位", ["CALVIN", "RLBench"], "single_arm", True, ["upright_bottle", "insert_peg"]),
    ("avoid_obstacle_detour", "避障绕行", "动态绕开桌面障碍物或人体肢体完成末端转移", 15.0, 60.0, "transit.avoid", "移动与定位", ["RoboCasa", "AgiBot World"], "mobile_manipulator", False, ["deliver_item", "clear_counter"]),
    ("navigate_to_station", "底盘导航至工位", "移动底盘自主导航并停靠至目标操作台前", 5.0, 30.0, "navigation.goto", "移动与定位", ["RoboCasa", "OXE"], "mobile_manipulator", False, ["fetch_from_fridge", "deliver_water"]),
    ("base_dock_align", "底盘精准停靠对准", "根据工位视觉标记完成底盘厘米级停靠对位", 10.0, 30.0, "navigation.dock", "移动与定位", ["RoboCasa", "AgiBot World"], "mobile_manipulator", False, ["load_dishwasher", "dock_charge"]),
    ("return_home_pose", "复位初始安全姿态", "双臂或单臂平滑回到标准待命姿态", 10.0, 40.0, "transit.home", "移动与定位", ["OXE", "DROID"], "single_arm", False, ["reset_workspace"]),

    # 2. 刚体抓取与释放 (16)
    ("grasp_top_down", "垂直顶抓", "自上而下对桌面刚体执行平行夹爪闭合抓取", 15.0, 60.0, "manipulation.grasp", "抓取与释放", ["OXE", "BridgeData V2", "DROID"], "single_arm", True, ["pick_and_place", "sort_objects"]),
    ("grasp_side", "侧向抓取", "从水平侧面抓取水杯、瓶罐等柱状物体", 15.0, 60.0, "manipulation.grasp", "抓取与释放", ["OXE", "RoboCasa", "AgiBot World"], "single_arm", True, ["pour_water", "serve_drink"]),
    ("pinch_small_object", "指尖精密捏取", "以微力捏取螺丝、芯片、硬币等微小目标", 25.0, 60.0, "manipulation.grasp", "抓取与释放", ["ALOHA", "AgiBot World"], "dexterous_hand", True, ["assemble_pcb", "pick_pill"]),
    ("power_grasp_heavy", "包络力抓重物", "多指或宽行程夹爪稳定包络抓取较重物体", 15.0, 50.0, "manipulation.grasp", "抓取与释放", ["AgiBot World", "OXE"], "dexterous_hand", True, ["carry_box", "move_pot"]),
    ("grasp_handle", "抓取把手/提手", "精准套入并抓紧水壶、篮子或抽屉把手", 15.0, 50.0, "manipulation.grasp", "抓取与释放", ["RoboCasa", "Ego4D"], "single_arm", True, ["pour_kettle", "open_fridge"]),
    ("grasp_rim", "抓取器皿边缘", "夹持碗、盘、杯口边缘而不触碰内部盛装物", 20.0, 60.0, "manipulation.grasp", "抓取与释放", ["BridgeData V2", "RoboCasa"], "single_arm", True, ["clear_dishes", "load_dishwasher"]),
    ("grasp_thin_card", "贴面拾取薄片", "借助桌面边缘滑移或指尖铲起拾取卡片/纸张", 25.0, 60.0, "manipulation.grasp", "抓取与释放", ["AgiBot World", "ALOHA"], "dexterous_hand", True, ["swipe_card", "sort_documents"]),
    ("grasp_cylindrical_rod", "抓取杆状物体", "沿轴线垂直方向稳定抓握笔、工具柄或管件", 15.0, 50.0, "manipulation.grasp", "抓取与释放", ["OXE", "RLBench"], "single_arm", True, ["write_note", "use_screwdriver"]),
    ("suction_pick", "真空吸盘吸取", "通过气动负压吸盘快速拾取平整表面包装盒", 10.0, 40.0, "manipulation.suction", "抓取与释放", ["OXE", "Industrial"], "single_arm", True, ["palletize_box", "bin_picking"]),
    ("lift_vertically", "垂直平稳抬起", "抓取闭合确认受力后垂直抬离支撑面防止拖拽", 15.0, 50.0, "manipulation.lift", "抓取与释放", ["OXE", "CALVIN"], "single_arm", True, ["pick_and_place", "weigh_object"]),
    ("place_on_surface", "平面平稳放置", "检测接触力后缓慢卸载并释放物体至目标桌面", 15.0, 50.0, "manipulation.place", "抓取与释放", ["OXE", "BridgeData V2"], "single_arm", True, ["pick_and_place", "set_table"]),
    ("place_in_container", "放入容器/筐内", "将物体精准投入篮筐、托盘、抽屉或收纳盒中", 15.0, 50.0, "manipulation.place", "抓取与释放", ["RoboCasa", "DROID"], "single_arm", True, ["tidy_desk", "pack_order"]),
    ("stack_on_object", "垂直堆叠对齐", "将当前物体精准叠放至另一物体顶面并保持重心稳定", 20.0, 60.0, "manipulation.place", "抓取与释放", ["CALVIN", "RLBench", "BridgeData V2"], "single_arm", True, ["stack_blocks", "stack_plates"]),
    ("hang_on_hook", "悬挂至挂钩", "将带环/手柄物体精准挂入挂钩或挂杆", 20.0, 60.0, "manipulation.place", "抓取与释放", ["RLBench", "AgiBot World"], "single_arm", True, ["hang_mug", "hang_clothes"]),
    ("drop_into_bin", "高位投放至回收箱", "移动至垃圾桶或分拣槽上方快速张开夹爪释放", 10.0, 40.0, "manipulation.place", "抓取与释放", ["OXE", "RoboCasa"], "single_arm", False, ["dispose_trash", "sort_recycling"]),
    ("gentle_release_fragile", "易碎品轻放释放", "力控缓冲接触并缓慢张开夹爪放置鸡蛋/玻璃器皿", 25.0, 60.0, "manipulation.place", "抓取与释放", ["AgiBot World", "Ego4D"], "single_arm", True, ["pack_eggs", "serve_wineglass"]),

    # 3. 非抓握操控与推动 (12)
    ("push_forward", "向前平推物体", "以末端侧面沿直线平稳推动桌面物体至目标区", 15.0, 50.0, "manipulation.non_prehensile", "非抓握操控", ["OXE", "BridgeData V2", "CALVIN"], "single_arm", True, ["push_to_goal", "clear_space"]),
    ("slide_along_surface", "贴面滑移对齐", "保持轻微下压力使物体紧贴台面滑动至定位边", 15.0, 50.0, "manipulation.non_prehensile", "非抓握操控", ["CALVIN", "AgiBot World"], "single_arm", True, ["align_tray", "push_block_to_wall"]),
    ("pull_closer", "向自身拉近物体", "勾住物体远端将其拉回工作空间核心区", 15.0, 50.0, "manipulation.non_prehensile", "非抓握操控", ["BridgeData V2", "DROID"], "single_arm", True, ["retrieve_out_of_reach"]),
    ("flip_object", "翻转物体", "借助支撑点或边缘将物体翻转 180 度", 20.0, 60.0, "manipulation.non_prehensile", "非抓握操控", ["BridgeData V2", "Ego4D"], "single_arm", True, ["flip_pancake", "flip_book"]),
    ("topple_upright", "扶正倾倒物体", "推动或挑起倒卧瓶罐使其恢复直立状态", 15.0, 50.0, "manipulation.non_prehensile", "非抓握操控", ["BridgeData V2", "OXE"], "single_arm", True, ["tidy_bottles", "recover_fallen_item"]),
    ("rotate_in_plane", "平面内旋正朝向", "不离地推动物体绕垂直轴旋转至目标角度", 15.0, 50.0, "manipulation.non_prehensile", "非抓握操控", ["CALVIN", "RLBench"], "single_arm", True, ["align_box", "orient_plate"]),
    ("sweep_cluster", "聚拢散落物", "以扫掠轨迹将桌面碎屑、积木或豆粒聚集成堆", 15.0, 50.0, "manipulation.non_prehensile", "非抓握操控", ["BridgeData V2", "RoboCasa"], "single_arm", True, ["sweep_crumbs", "collect_parts"]),
    ("poke_separate", "拨离粘连/紧挨物体", "用指尖轻拨分离堆叠或紧贴的物体以创造抓取空间", 20.0, 60.0, "manipulation.non_prehensile", "非抓握操控", ["AgiBot World", "DROID"], "single_arm", True, ["declutter_bin", "singulate_part"]),
    ("nudge_fine_position", "微推精调位置", "毫米级轻推修正物体最终摆放位置", 20.0, 60.0, "manipulation.non_prehensile", "非抓握操控", ["ALOHA", "AgiBot World"], "single_arm", True, ["align_coaster", "fine_dock_part"]),
    ("tap_activate", "轻敲/点触触发", "快速轻触屏幕、感应区或弹性卡扣", 20.0, 60.0, "manipulation.non_prehensile", "非抓握操控", ["AgiBot World", "Ego4D"], "single_arm", True, ["tap_touchscreen", "wake_device"]),
    ("tilt_wedge_under", "撬起/铲入底面", "末端倾斜贴台面铲入扁平物体下方创造抓点", 20.0, 60.0, "manipulation.non_prehensile", "非抓握操控", ["AgiBot World", "RLBench"], "single_arm", True, ["scoop_spatula", "lift_flat_box"]),
    ("roll_cylinder", "滚动柱状物体", "轻推使滚筒、胶带卷或水果沿平面滚动到位", 15.0, 50.0, "manipulation.non_prehensile", "非抓握操控", ["Ego4D", "OXE"], "single_arm", True, ["roll_dough", "position_cylinder"]),

    # 4. 铰接体与日常机构操作 (14)
    ("close_drawer", "推关抽屉", "沿导轨反方向平稳推合抽屉直至完全关闭", 10.0, 50.0, "manipulation.articulated", "铰接体操控", ["OXE", "RoboCasa", "CALVIN"], "single_arm", True, ["store_item_in_drawer"]),
    ("open_hinged_door", "拉开平开门", "沿门轴圆弧轨迹顺应拉开门柜、冰箱或微波炉门", 10.0, 50.0, "manipulation.articulated", "铰接体操控", ["RoboCasa", "DROID", "OXE"], "single_arm", True, ["heat_food_microwave", "fetch_from_fridge"]),
    ("close_hinged_door", "关闭平开门", "沿圆弧轨迹推合柜门或家电门并确认锁扣闭合", 10.0, 50.0, "manipulation.articulated", "铰接体操控", ["RoboCasa", "DROID"], "single_arm", True, ["close_fridge", "close_microwave"]),
    ("open_sliding_door", "推拉平移门", "沿水平滑轨方向顺滑拉开或关闭移门", 10.0, 50.0, "manipulation.articulated", "铰接体操控", ["CALVIN", "RoboCasa"], "single_arm", True, ["access_cabinet"]),
    ("turn_knob_cw", "顺时针旋转旋钮", "夹持灶具、烤箱或仪器旋钮顺时针旋转至目标刻度", 15.0, 60.0, "manipulation.articulated", "铰接体操控", ["RoboCasa", "RLBench", "AgiBot World"], "single_arm", True, ["turn_on_stove", "set_timer"]),
    ("turn_knob_ccw", "逆时针旋转旋钮", "逆时针旋转旋钮实现关闭或调低档位", 15.0, 60.0, "manipulation.articulated", "铰接体操控", ["RoboCasa", "RLBench"], "single_arm", True, ["turn_off_stove"]),
    ("press_button", "按压按钮", "沿垂直轴向施加触发力按压启动键、电梯键或微动开关", 15.0, 60.0, "manipulation.articulated", "铰接体操控", ["OXE", "CALVIN", "RoboCasa"], "single_arm", True, ["start_coffee_machine", "call_elevator"]),
    ("toggle_switch", "拨动拨片开关", "单向拨动灯开关、电源翘板开关或拨码开关", 15.0, 60.0, "manipulation.articulated", "铰接体操控", ["CALVIN", "AgiBot World"], "single_arm", True, ["turn_on_light", "power_on_strip"]),
    ("unscrew_cap", "拧开瓶盖", "多圈逆时针旋拧分离瓶盖或罐盖", 20.0, 60.0, "manipulation.articulated", "铰接体操控", ["AgiBot World", "Ego4D", "ALOHA"], "dual_arm", True, ["open_bottle_and_pour"]),
    ("screw_cap", "拧紧瓶盖", "对准螺纹顺时针旋紧瓶盖直至力矩达标", 20.0, 60.0, "manipulation.articulated", "铰接体操控", ["AgiBot World", "Ego4D"], "dual_arm", True, ["seal_bottle"]),
    ("pull_zipper", "拉动拉链", "沿拉链齿轨顺应拉合或拉开包袋/衣物拉链", 20.0, 60.0, "manipulation.articulated", "铰接体操控", ["ALOHA", "AgiBot World"], "dual_arm", True, ["open_ziploc_bag", "pack_backpack"]),
    ("press_pump_dispenser", "按压泵头出液", "垂直下压洗手液、洗洁精或咖啡糖浆泵头", 15.0, 50.0, "manipulation.articulated", "铰接体操控", ["Ego4D", "RoboCasa"], "single_arm", True, ["dispense_soap", "wash_dishes"]),
    ("lift_lid", "掀开器皿盖子", "捏住锅盖、盒盖或翻盖垃圾桶盖向上掀开", 15.0, 50.0, "manipulation.articulated", "铰接体操控", ["BridgeData V2", "RoboCasa"], "single_arm", True, ["uncover_pot", "open_lunchbox"]),
    ("operate_faucet_lever", "开关水龙头拨杆", "抬起/拨动水龙头手柄控制水流开关与冷热方向", 15.0, 50.0, "manipulation.articulated", "铰接体操控", ["RoboCasa", "Ego4D"], "single_arm", True, ["wash_fruit", "rinse_cup"]),

    # 5. 精密装配与插拔 (14)
    ("insert_peg_in_hole", "轴孔精密插装", "基于力/位混合控制完成圆柱或方形轴的顺应插入", 30.0, 60.0, "manipulation.assembly", "精密装配", ["ALOHA", "AgiBot World", "RLBench"], "single_arm", True, ["assemble_gear", "insert_battery"]),
    ("unplug_connector", "拔出插头/连接器", "沿轴向施加稳定拉力拔出电源插头或线束端子", 20.0, 60.0, "manipulation.assembly", "精密装配", ["RLBench", "AgiBot World"], "single_arm", True, ["unplug_charger", "replace_cable"]),
    ("plug_usb_cable", "插接 USB/数据线", "高精视觉对准后沿插槽方向推入数据线接头", 30.0, 60.0, "manipulation.assembly", "精密装配", ["ALOHA", "AgiBot World"], "dual_arm", True, ["connect_device", "charge_phone"]),
    ("plug_power_cord", "插入电源插座", "对准国标/美标插孔施加轴向推力完成通电插接", 25.0, 60.0, "manipulation.assembly", "精密装配", ["RLBench", "AgiBot World"], "single_arm", True, ["plug_appliance"]),
    ("snap_fit_clip", "扣合卡扣/盒盖", "对准边缘按压直至听/测得卡扣锁紧到位反馈", 20.0, 60.0, "manipulation.assembly", "精密装配", ["AgiBot World", "ALOHA"], "dual_arm", True, ["close_food_container", "assemble_housing"]),
    ("unsnap_clip", "掰开卡扣解锁", "指尖向外轻掰盒盖或线束卡扣解除锁止", 20.0, 60.0, "manipulation.assembly", "精密装配", ["AgiBot World", "Ego4D"], "dual_arm", True, ["open_storage_box"]),
    ("fasten_screw", "旋拧紧固螺钉", "对准螺孔旋转紧固螺钉并监测终紧力矩", 25.0, 60.0, "manipulation.assembly", "精密装配", ["AgiBot World", "Industrial"], "single_arm", True, ["assemble_bracket"]),
    ("place_ring_on_peg", "套环至立柱", "将环状零件套入立柱并沿轴线滑落到底", 20.0, 60.0, "manipulation.assembly", "精密装配", ["RLBench", "OXE"], "single_arm", True, ["stack_rings"]),
    ("thread_cord_through_hole", "穿线/穿带入孔", "将柔性线头或绑带穿过狭小孔眼或扣环", 30.0, 60.0, "manipulation.assembly", "精密装配", ["ALOHA", "AgiBot World"], "dual_arm", True, ["tie_shoelace", "route_harness"]),
    ("slide_onto_rail", "沿导轨滑入卡槽", "对准导轨槽口平稳推入托盘、电池包或抽屉盒", 20.0, 60.0, "manipulation.assembly", "精密装配", ["RoboCasa", "AgiBot World"], "single_arm", True, ["insert_oven_tray", "install_battery"]),
    ("magnetic_dock", "磁吸辅助对接", "靠近磁吸接口后顺应磁力引导完成自动贴合", 20.0, 50.0, "manipulation.assembly", "精密装配", ["AgiBot World", "OXE"], "single_arm", True, ["dock_stylus", "attach_magsafe"]),
    ("insert_card_slot", "插卡入槽", "将门禁卡、SD 卡或名片沿窄槽平稳推入", 25.0, 60.0, "manipulation.assembly", "精密装配", ["AgiBot World", "ALOHA"], "single_arm", True, ["insert_sd_card", "swipe_badge"]),
    ("peel_and_stick_label", "揭取并粘贴标签", "从底纸揭下不干胶标签并平整贴附到指定区域", 25.0, 60.0, "manipulation.assembly", "精密装配", ["AgiBot World", "Industrial"], "dual_arm", True, ["label_package"]),
    ("lock_latch", "扣紧搭扣/门闩", "拨动或压下机械插销完成锁定", 15.0, 50.0, "manipulation.assembly", "精密装配", ["RoboCasa", "AgiBot World"], "single_arm", True, ["secure_case"]),

    # 6. 柔性物体与织物操作 (12)
    ("flatten_cloth", "展平布料/毛巾", "向四周轻拉或抚平使皱褶布料平铺于桌面", 15.0, 50.0, "manipulation.deformable", "柔性物体", ["BridgeData V2", "ALOHA", "AgiBot World"], "dual_arm", True, ["fold_towel", "fold_tshirt"]),
    ("fold_cloth_half", "对折织物", "抓起织物一侧两角精准叠合到另一侧边线", 15.0, 50.0, "manipulation.deformable", "柔性物体", ["BridgeData V2", "ALOHA", "AgiBot World"], "dual_arm", True, ["fold_towel", "fold_tshirt"]),
    ("roll_cloth", "卷折毛巾/衣物", "从布料一端连续向另一端卷成紧凑圆柱状", 15.0, 50.0, "manipulation.deformable", "柔性物体", ["Ego4D", "AgiBot World"], "dual_arm", True, ["pack_luggage"]),
    ("grasp_cloth_corner", "定位并捏起布角", "在揉成一团的衣物中识别并精准捏起指定角点", 20.0, 60.0, "manipulation.deformable", "柔性物体", ["ALOHA", "AgiBot World"], "single_arm", True, ["unfold_garment", "fold_tshirt"]),
    ("smooth_wrinkles", "单手/双手抚平褶皱", "以轻柔接触压力沿布面向外抚平局部褶皱", 15.0, 50.0, "manipulation.deformable", "柔性物体", ["AgiBot World", "Ego4D"], "dual_arm", True, ["make_bed", "fold_tshirt"]),
    ("open_plastic_bag", "撑开软袋袋口", "双臂配合拉扯或搓开塑料袋/包装袋口便于装物", 20.0, 60.0, "manipulation.deformable", "柔性物体", ["AgiBot World", "Ego4D"], "dual_arm", True, ["bag_groceries", "line_trash_bin"]),
    ("seal_bag_mouth", "封口/扎紧袋口", "收拢软袋开口完成压合密封条或扭转扎口", 20.0, 60.0, "manipulation.deformable", "柔性物体", ["AgiBot World", "ALOHA"], "dual_arm", True, ["store_snacks", "tie_trash_bag"]),
    ("untie_knot", "解开软绳绳结", "双指配合松动并抽拉解开绳索或袋口活结", 25.0, 60.0, "manipulation.deformable", "柔性物体", ["AgiBot World", "Ego4D"], "dual_arm", True, ["unbundle_cable"]),
    ("tear_open_pouch", "撕开软包装袋", "双手捏住包装袋撕口两侧反向发力撕开", 20.0, 60.0, "manipulation.deformable", "柔性物体", ["AgiBot World", "Ego4D"], "dual_arm", True, ["open_snack_pack", "prepare_ingredients"]),
    ("stretch_elastic_band", "拉伸弹性带/皮筋", "双臂受控张开拉伸橡皮筋或弹性绳套入目标", 20.0, 60.0, "manipulation.deformable", "柔性物体", ["ALOHA", "AgiBot World"], "dual_arm", True, ["bundle_items"]),
    ("coil_cable", "盘绕整理线缆", "双手交替将充电线或网线盘绕成规整线圈", 20.0, 60.0, "manipulation.deformable", "柔性物体", ["AgiBot World", "Ego4D"], "dual_arm", True, ["organize_desk"]),
    ("drape_over_support", "搭挂衣物至椅背/衣架", "将展开的织物平稳搭放在衣架或横杆上", 15.0, 50.0, "manipulation.deformable", "柔性物体", ["AgiBot World", "Ego4D"], "dual_arm", True, ["hang_shirt"]),

    # 7. 流体、颗粒与餐饮操作 (12)
    ("scoop_granular", "舀取颗粒物", "持勺探入米、豆或咖啡粉中旋转舀取定量颗粒", 15.0, 50.0, "manipulation.fluid_granular", "流体与餐饮", ["Ego4D", "AgiBot World", "RoboCasa"], "single_arm", True, ["make_coffee", "serve_rice"]),
    ("stir_in_vessel", "容器内圆周搅拌", "持勺或搅拌棒沿容器内壁作连续圆周搅拌", 15.0, 50.0, "manipulation.fluid_granular", "流体与餐饮", ["Ego4D", "AgiBot World", "RoboCasa"], "single_arm", True, ["make_coffee", "cook_soup"]),
    ("scrape_surface", "刮取残留物", "用刮刀贴合碗壁或案板刮集食材或酱料", 15.0, 50.0, "manipulation.fluid_granular", "流体与餐饮", ["Ego4D", "AgiBot World"], "single_arm", True, ["transfer_chopped_food"]),
    ("shake_container", "摇晃混合/撒粉", "往复摇动调料瓶或摇摇杯实现均匀撒料或混合", 20.0, 60.0, "manipulation.fluid_granular", "流体与餐饮", ["Ego4D", "AgiBot World"], "single_arm", True, ["season_dish", "mix_drink"]),
    ("dispense_drop", "精准滴加液体", "轻捏滴管或微倾油瓶控制逐滴滴加用量", 25.0, 60.0, "manipulation.fluid_granular", "流体与餐饮", ["AgiBot World", "Lab"], "single_arm", True, ["pipette_reagent", "add_oil"]),
    ("wipe_spill", "擦拭液态污渍", "持抹布或纸巾以适中下压力往复擦净桌面水渍", 15.0, 50.0, "manipulation.fluid_granular", "流体与餐饮", ["BridgeData V2", "RoboCasa", "AgiBot World"], "single_arm", True, ["clean_table", "clean_counter"]),
    ("spray_liquid", "喷壶按压喷洒", "对准目标区域扣动喷壶扳机喷洒清洁剂或清水", 15.0, 50.0, "manipulation.fluid_granular", "流体与餐饮", ["Ego4D", "RoboCasa"], "single_arm", True, ["clean_window", "water_plant"]),
    ("strain_liquid", "滤网沥水/过滤", "倾倒液体通过滤网分离固体食材与汤水", 10.0, 40.0, "manipulation.fluid_granular", "流体与餐饮", ["Ego4D", "RoboCasa"], "dual_arm", True, ["rinse_vegetables", "brew_tea"]),
    ("slice_food", "持刀切分食材", "保持稳定进给与下切动作将软质食材切成片/块", 20.0, 60.0, "manipulation.fluid_granular", "流体与餐饮", ["Ego4D", "AgiBot World"], "dual_arm", True, ["prepare_salad", "cut_fruit"]),
    ("spread_paste", "涂抹酱料", "使用餐刀将果酱或黄油均匀涂抹于面包表面", 15.0, 50.0, "manipulation.fluid_granular", "流体与餐饮", ["Ego4D", "AgiBot World"], "dual_arm", True, ["make_sandwich"]),
    ("dip_in_sauce", "蘸取酱料/浸润", "将食物或刷头浸入容器液面后提起控干", 15.0, 50.0, "manipulation.fluid_granular", "流体与餐饮", ["Ego4D", "AgiBot World"], "single_arm", True, ["brush_oil", "dip_snack"]),
    ("pour_slow_precision", "细流精准注水", "手冲壶或烧杯高稳态小角度控制细流定点注入", 15.0, 60.0, "manipulation.fluid_granular", "流体与餐饮", ["AgiBot World", "Ego4D"], "single_arm", True, ["pour_over_coffee", "fill_beaker"]),

    # 8. 工具使用与末端协同 (10)
    ("use_tongs_pick", "食物夹夹取", "控制夹爪开合间接驱动食品夹夹取面包或热食", 20.0, 60.0, "manipulation.tool_use", "工具使用", ["AgiBot World", "Ego4D"], "single_arm", True, ["serve_bakery", "plate_salad"]),
    ("use_scissors_cut", "剪刀剪切", "操纵剪刀手柄开合沿目标线剪断纸张、胶带或包装", 25.0, 60.0, "manipulation.tool_use", "工具使用", ["AgiBot World", "Ego4D"], "dual_arm", True, ["unbox_parcel", "cut_tape"]),
    ("use_brush_sweep", "刷子清扫", "持小刷沿定向往复清扫台面碎屑至簸箕", 15.0, 50.0, "manipulation.tool_use", "工具使用", ["RoboCasa", "Ego4D"], "dual_arm", True, ["sweep_counter"]),
    ("use_sponge_scrub", "海绵刷洗器皿", "持湿海绵沿碗盘内外壁画圈刷洗油污", 15.0, 50.0, "manipulation.tool_use", "工具使用", ["RoboCasa", "Ego4D"], "dual_arm", True, ["wash_dishes"]),
    ("use_spatula_flip", "锅铲铲翻", "将锅铲探入食材底部抬起并翻面", 20.0, 60.0, "manipulation.tool_use", "工具使用", ["Ego4D", "RoboCasa"], "single_arm", True, ["fry_egg", "stir_fry"]),
    ("use_screwdriver_turn", "螺丝刀旋拧", "持螺丝刀对准十字/一字槽口施加轴压并旋转", 25.0, 60.0, "manipulation.tool_use", "工具使用", ["AgiBot World", "Industrial"], "single_arm", True, ["repair_device", "assemble_furniture"]),
    ("use_scanner_aim", "扫码枪对准扫描", "持扫码枪调整距离与倾角对准商品条码并触发", 15.0, 50.0, "manipulation.tool_use", "工具使用", ["AgiBot World", "Retail"], "single_arm", False, ["checkout_item", "inventory_check"]),
    ("use_stapler_press", "订书机装订", "将纸张推入订书机槽口并垂直施压完成装订", 15.0, 50.0, "manipulation.tool_use", "工具使用", ["AgiBot World", "Office"], "dual_arm", True, ["bind_documents"]),
    ("use_vacuum_pass", "吸尘器吸头巡扫", "持手持吸尘器沿预定覆盖路径贴面移动吸尘", 10.0, 40.0, "manipulation.tool_use", "工具使用", ["RoboCasa", "AgiBot World"], "mobile_manipulator", True, ["vacuum_sofa", "clean_desk"]),
    ("use_chopsticks_grasp", "筷子夹取食物", "灵巧手协同控制筷子尖端夹起块状食材", 30.0, 60.0, "manipulation.tool_use", "工具使用", ["AgiBot World", "Ego4D"], "dexterous_hand", True, ["serve_asian_food"]),

    # 9. 双手协同与灵巧手操作 (12)
    ("bimanual_handover", "双臂空中交接", "主臂递送至交接区，从臂闭合受力确认后主臂释放", 20.0, 60.0, "bimanual.handover", "双手与灵巧", ["ALOHA", "AgiBot World", "OXE"], "dual_arm", True, ["transfer_across_workspace", "reorient_for_insert"]),
    ("bimanual_hold_and_operate", "一手稳固一手操作", "辅助臂按住容器/底板防止位移，主臂完成旋拧或插入", 20.0, 60.0, "bimanual.coordinated", "双手与灵巧", ["ALOHA", "AgiBot World"], "dual_arm", True, ["unscrew_jar", "insert_usb"]),
    ("bimanual_lift_large", "双臂同步抬举大件", "双臂对称夹持托盘、纸箱或锅具两侧同步平举", 15.0, 50.0, "bimanual.lift", "双手与灵巧", ["AgiBot World", "OXE"], "dual_arm", True, ["carry_tray", "move_carton"]),
    ("bimanual_place_large", "双臂同步平稳放置", "双臂保持水平姿态同步下降触面并同时释放大件", 15.0, 50.0, "bimanual.place", "双手与灵巧", ["AgiBot World", "OXE"], "dual_arm", True, ["serve_tray", "stack_cartons"]),
    ("bimanual_align_insert", "双臂空中对准插接", "双臂分别持公母接头在空中闭环对准并完成插合", 30.0, 60.0, "bimanual.assembly", "双手与灵巧", ["ALOHA", "AgiBot World"], "dual_arm", True, ["cap_pen", "connect_hose"]),
    ("bimanual_pour_steady", "双手协同倾倒", "一手扶稳接液杯，另一手持壶精准倾倒防洒漏", 15.0, 50.0, "bimanual.coordinated", "双手与灵巧", ["AgiBot World", "Ego4D"], "dual_arm", True, ["pour_tea", "fill_water"]),
    ("bimanual_spread_sheet", "双臂同步展开大布", "双臂抓取织物两角同步向两侧拉展铺平", 15.0, 50.0, "bimanual.deformable", "双手与灵巧", ["ALOHA", "AgiBot World"], "dual_arm", True, ["fold_shirt", "make_bed"]),
    ("bimanual_fold_box", "双手折叠纸盒", "双臂依次折合纸盒折翼并插入锁舌成型", 20.0, 60.0, "bimanual.assembly", "双手与灵巧", ["AgiBot World", "Industrial"], "dual_arm", True, ["pack_express_box"]),
    ("bimanual_bag_and_fill", "一手撑袋一手装物", "辅助手撑开软袋开口，主手将物品放入袋内", 15.0, 50.0, "bimanual.coordinated", "双手与灵巧", ["AgiBot World", "Retail"], "dual_arm", True, ["pack_groceries"]),
    ("in_hand_regrasp", "手内重抓取调姿", "多指灵巧手在不放下物体的情况下手指交替调整抓姿", 30.0, 60.0, "dexterous.regrasp", "双手与灵巧", ["AgiBot World", "DexMimic"], "dexterous_hand", True, ["reorient_tool", "spin_pen"]),
    ("finger_gaiting_rotate", "指尖步态旋转物体", "多指交替拨动实现掌中球体/方块连续旋转", 30.0, 60.0, "dexterous.rotate", "双手与灵巧", ["DexMimic", "AgiBot World"], "dexterous_hand", True, ["inspect_360", "twist_cap"]),
    ("dexterous_typing_key", "单指精准敲击按键", "灵巧手伸出食指依次精准按压键盘或密码按键", 20.0, 60.0, "dexterous.press", "双手与灵巧", ["AgiBot World", "Office"], "dexterous_hand", True, ["enter_passcode", "operate_pos"]),

    # 10. 全身协调、主动感知与异常恢复 (10)
    ("wholebody_squat_pick", "屈膝下蹲低位拾取", "人形/升降机身协同下蹲触达低矮层板或地面拾物", 10.0, 40.0, "wholebody.squat", "全身与恢复", ["AgiBot World", "Humanoid"], "humanoid", True, ["pick_from_floor", "load_bottom_shelf"]),
    ("wholebody_reach_high", "机身升起高位取物", "躯干升降或伸展触达高处货架或吊柜取放物品", 10.0, 40.0, "wholebody.reach", "全身与恢复", ["AgiBot World", "Humanoid"], "humanoid", True, ["fetch_top_shelf"]),
    ("active_look_around", "主动转头/移腕消遮挡", "调整头部或腕部相机视角以观测被遮挡目标", 10.0, 30.0, "perception.active_look", "全身与恢复", ["RoboCasa", "AgiBot World"], "humanoid", False, ["search_hidden_object", "verify_placement"]),
    ("tactile_edge_explore", "触觉探边定位", "在视觉受阻时通过轻触感知物体轮廓与孔位边界", 25.0, 60.0, "perception.tactile", "全身与恢复", ["AgiBot World", "ALOHA"], "dexterous_hand", True, ["blind_insert", "find_switch_in_dark"]),
    ("slip_recovery_regrip", "滑移防掉落补抓", "检测到触觉滑移或夹爪位移异常时瞬时增大握力或微调补抓", 30.0, 60.0, "recovery.slip", "全身与恢复", ["AgiBot World", "Tactile"], "dexterous_hand", True, ["carry_slippery_bottle"]),
    ("collision_compliant_backoff", "碰撞顺应回退", "触发力矩/碰撞阈值后立即卸力并沿反方向回撤安全距离", 20.0, 60.0, "recovery.backoff", "全身与恢复", ["OXE", "AgiBot World"], "single_arm", True, ["safe_retry_grasp"]),
    ("jam_dither_release", "卡滞微幅抖动脱困", "装配或抽拉发生卡死时施加小幅高频顺应抖动脱困", 30.0, 60.0, "recovery.unjam", "全身与恢复", ["AgiBot World", "Industrial"], "single_arm", True, ["insert_peg_retry", "open_stuck_drawer"]),
    ("reattempt_grasp_after_miss", "抓空检测与二次重抓", "闭合后检测夹爪全闭（抓空）自动张开重估位姿并重抓", 15.0, 50.0, "recovery.regrasp", "全身与恢复", ["BridgeData V2", "AgiBot World"], "single_arm", True, ["robust_pick_and_place"]),
    ("pick_up_dropped_item", "跌落物重拾恢复", "识别操作中意外掉落的目标并重新规划拾取归位", 15.0, 50.0, "recovery.dropped", "全身与恢复", ["AgiBot World", "RoboCasa"], "mobile_manipulator", True, ["robust_delivery"]),
    ("verify_task_completion", "终态视觉核验", "动作完成后退至观测位核验目标状态是否满足验收条件", 10.0, 30.0, "perception.verify", "全身与恢复", ["RoboCasa", "AgiBot World"], "single_arm", False, ["closed_loop_tidy"]),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="幂等灌入 120+ 具身标准原子技能库")
    parser.add_argument(
        "--project-id",
        type=UUID,
        default=DEFAULT_PROJECT_ID,
        help="目标项目 UUID（默认灌入演示/主项目）",
    )
    parser.add_argument(
        "--admin-email",
        default=DEFAULT_ADMIN_EMAIL,
        help="归属管理员邮箱",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    now = datetime.now(UTC)
    with get_session_factory()() as session:
        user = session.scalar(select(User).where(User.email == args.admin_email))
        if user is None:
            raise RuntimeError(f"未找到账号 {args.admin_email}，请先初始化管理员账号")

        member = session.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == args.project_id,
                ProjectMember.user_id == user.id,
            )
        )
        if member is None:
            session.add(
                ProjectMember(
                    project_id=args.project_id,
                    user_id=user.id,
                    role="owner",
                    created_at=now,
                )
            )

        created = 0
        skipped = 0
        for (
            action_id,
            name,
            desc,
            fmin,
            fmax,
            expert_key,
            category,
            benchmarks,
            embodiment,
            contact_rich,
            composable_into,
        ) in ATOMIC_SKILL_TAXONOMY:
            exists = session.scalar(
                select(AtomicSkillExpertModel).where(
                    AtomicSkillExpertModel.project_id == args.project_id,
                    AtomicSkillExpertModel.action_id == action_id,
                    AtomicSkillExpertModel.version == 1,
                )
            )
            if exists is not None:
                skipped += 1
                continue
            session.add(
                AtomicSkillExpertModel(
                    id=uuid4(),
                    project_id=args.project_id,
                    action_id=action_id,
                    name=name,
                    description=desc,
                    fps_min=fmin,
                    fps_max=fmax,
                    fps_min_inclusive=True,
                    fps_max_inclusive=True,
                    expert_key=expert_key,
                    version=1,
                    enabled=True,
                    extension_config={
                        "skill_level": "atomic",
                        "category": category,
                        "source_benchmarks": benchmarks,
                        "embodiment": embodiment,
                        "contact_rich": contact_rich,
                        "composable_into": composable_into,
                    },
                    created_at=now,
                    updated_at=now,
                    created_by=user.id,
                    updated_by=user.id,
                )
            )
            created += 1

        session.commit()
        total = session.query(AtomicSkillExpertModel).filter(
            AtomicSkillExpertModel.project_id == args.project_id
        ).count()
        print(
            f"原子技能标准库灌入完成：本次新增 {created} 条，已存在跳过 {skipped} 条，"
            f"项目 {args.project_id} 当前共有 {total} 条原子技能专家。"
        )


if __name__ == "__main__":
    main()
