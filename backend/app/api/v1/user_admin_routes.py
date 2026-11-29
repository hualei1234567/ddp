"""平台管理员账号管理路由（``/api/v1/users``）。

与项目成员接口的分工：``/projects/{id}/members`` 管"谁在哪个项目里、什么角色"，
本模块管"平台上存在哪些账号、是不是管理员、能不能登录"。两者共用同一张
``users`` 表，但权限入口不同——前者要求项目 OWNER，后者要求平台管理员。
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import require_platform_admin
from app.api.v1.auth_dependencies import AuthServiceDep
from app.api.v1.auth_schemas import (
    PasswordResetIn,
    UserCreateIn,
    UserOut,
    UserPatchIn,
)
from app.api.v1.preconditions import require_expected_version
from app.api.v1.schemas import PageOut
from app.domain.identity.models import Principal

router = APIRouter(prefix="/users", tags=["users"])

PlatformAdmin = Annotated[Principal, Depends(require_platform_admin)]
ExpectedVersion = Annotated[int, Depends(require_expected_version)]
StatusQuery = Annotated[str | None, Query(pattern="^(ACTIVE|DISABLED)$")]
CursorQuery = Annotated[str | None, Query(max_length=512)]
LimitQuery = Annotated[int, Query(ge=1, le=100)]

_NO_CONTENT = Response(status_code=204)


@router.get("", response_model=PageOut[UserOut])
def list_users(
    _admin: PlatformAdmin,
    service: AuthServiceDep,
    status: StatusQuery = None,
    cursor: CursorQuery = None,
    limit: LimitQuery = 20,
) -> PageOut[UserOut]:
    page = service.list_users(status=status, cursor=cursor, limit=limit)
    return PageOut(
        items=[UserOut.from_domain(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.post("", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreateIn,
    _admin: PlatformAdmin,
    service: AuthServiceDep,
) -> UserOut:
    user = service.admin_create_user(
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        platform_role=payload.platform_role,
    )
    return UserOut.from_domain(user)


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: UUID, _admin: PlatformAdmin, service: AuthServiceDep) -> UserOut:
    return UserOut.from_domain(service.get_user(user_id))


@router.patch("/{user_id}", response_model=UserOut)
def patch_user(
    user_id: UUID,
    payload: UserPatchIn,
    admin: PlatformAdmin,
    service: AuthServiceDep,
    expected_version: ExpectedVersion,
) -> UserOut:
    updated = service.admin_update_user(
        actor_id=admin.user_id,
        user_id=user_id,
        display_name=payload.display_name,
        platform_role=payload.platform_role,
        status=payload.status,
        expected_version=expected_version,
    )
    return UserOut.from_domain(updated)


@router.post("/{user_id}/password-reset", status_code=204)
def reset_password(
    user_id: UUID,
    payload: PasswordResetIn,
    _admin: PlatformAdmin,
    service: AuthServiceDep,
) -> Response:
    service.admin_reset_password(user_id=user_id, new_password=payload.new_password)
    return _NO_CONTENT
