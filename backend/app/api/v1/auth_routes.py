"""认证 HTTP 路由：注册、登录、刷新、登出、自助改密。

除 ``/auth/password`` 外全部**匿名可访问**（登录本身就是在换取凭据）。
限流由既有中间件按 ``/api/v1/auth`` 前缀统一施加（见 ``rate_limit.py``），
本模块不重复实现计数。
"""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.api.deps import CurrentPrincipal
from app.api.v1.auth_dependencies import AuthServiceDep
from app.api.v1.auth_schemas import (
    AuthConfigOut,
    AuthSessionOut,
    ChangePasswordIn,
    LoginIn,
    LogoutIn,
    RefreshIn,
    RegisterIn,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_NO_CONTENT = Response(status_code=204)


@router.get("/config", response_model=AuthConfigOut)
def get_auth_config(service: AuthServiceDep) -> AuthConfigOut:
    """前端登录页据此决定是否展示注册入口与引导令牌输入框。"""
    return AuthConfigOut.from_domain(service.registration_config())


@router.post("/register", response_model=AuthSessionOut, status_code=201)
def register(payload: RegisterIn, service: AuthServiceDep) -> AuthSessionOut:
    session = service.register(
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        bootstrap_token=payload.bootstrap_token,
    )
    return AuthSessionOut.from_domain(session)


@router.post("/login", response_model=AuthSessionOut)
def login(payload: LoginIn, service: AuthServiceDep) -> AuthSessionOut:
    session = service.login(email=payload.email, password=payload.password)
    return AuthSessionOut.from_domain(session)


@router.post("/refresh", response_model=AuthSessionOut)
def refresh(payload: RefreshIn, service: AuthServiceDep) -> AuthSessionOut:
    session = service.refresh(payload.refresh_token)
    return AuthSessionOut.from_domain(session)


@router.post("/logout", status_code=204)
def logout(payload: LogoutIn, service: AuthServiceDep) -> Response:
    service.logout(payload.refresh_token)
    return _NO_CONTENT


@router.post("/password", status_code=204)
def change_password(
    payload: ChangePasswordIn,
    principal: CurrentPrincipal,
    service: AuthServiceDep,
) -> Response:
    service.change_password(
        user_id=principal.user_id,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    return _NO_CONTENT
