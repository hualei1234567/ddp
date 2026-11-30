"""阶段 3 标注域路由聚合。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    annotation_ai,
    annotation_catalog,
    annotation_judge_calibration,
    annotation_operations,
    annotation_overdue_routes,
    annotation_quality,
    annotation_quality_check_routes,
    annotation_results,
    annotation_work,
)

router = APIRouter()
router.include_router(annotation_catalog.router)
router.include_router(annotation_work.router)
router.include_router(annotation_overdue_routes.router)
router.include_router(annotation_results.router)
router.include_router(annotation_quality.router)
router.include_router(annotation_quality_check_routes.router)
router.include_router(annotation_ai.router)
# V61-017：judge 校准与漂移的纯计算端点。放在质量域之后——它消费的是
# 「人工 ground truth 与 judge 判决的配对」，语义上属于质量度量。
router.include_router(annotation_judge_calibration.router)
# V61-018：项目级运营快照。与 /metrics 的全局运维视角不同，这是项目视角。
router.include_router(annotation_operations.router)
