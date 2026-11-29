"""身份与项目上下文领域异常。

领域层不依赖 HTTP；``code`` 与 ``http_status`` 只是稳定语义标签，
由应用层统一翻译成 ``{"error": {...}}`` 响应体，避免领域层 import FastAPI。

错误语义刻意区分：
- ``invalid_credentials``：邮箱或密码错误（**不**区分哪一个，防账号枚举）；
- ``account_disabled``：账号被管理员停用；
- ``account_locked``：连续失败触发的临时锁定（与停用不同，到期自动解除）；
- ``refresh_token_reused``：旧刷新令牌被重复使用，按疑似窃取处理，整族吊销。
"""

from __future__ import annotations


class CrossProjectAccessError(ValueError):
    """检测到资源与当前项目上下文不一致，即潜在 IDOR / 跨项目访问。

    ``project_scope_denied`` 与泛化的 ``forbidden`` 必须区分：前者是**安全信号**
    （有人在尝试跨项目访问不属于自己的资源，通常意味着 ID 枚举或客户端 bug），
    应当单独告警与计数；后者只是"这个账号没这个权限"，是正常业务结果。
    两者混用会让真正的越权探测淹没在普通的权限拒绝里。
    """

    code = "project_scope_denied"


class IdentityDomainError(ValueError):
    """身份域可预期错误的基类。"""

    code = "identity_invalid"
    http_status = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidEmailError(IdentityDomainError):
    """邮箱格式不合法。"""

    code = "email_invalid"
    http_status = 422


class WeakPasswordError(IdentityDomainError):
    """密码不满足最低强度策略。"""

    code = "password_weak"
    http_status = 422


class InvalidCredentialsError(IdentityDomainError):
    """邮箱或密码错误；对外不区分具体哪一项。"""

    code = "invalid_credentials"
    http_status = 401


class AccountDisabledError(IdentityDomainError):
    """账号已被停用，登录与刷新一律拒绝。"""

    code = "account_disabled"
    http_status = 403


class AccountLockedError(IdentityDomainError):
    """连续失败触发临时锁定。"""

    code = "account_locked"
    http_status = 423


class EmailAlreadyRegisteredError(IdentityDomainError):
    """邮箱已被注册。"""

    code = "email_taken"
    http_status = 409


class RefreshTokenInvalidError(IdentityDomainError):
    """刷新令牌不存在、已过期或已吊销。"""

    code = "refresh_token_invalid"
    http_status = 401


class RefreshTokenReusedError(RefreshTokenInvalidError):
    """已轮换的刷新令牌被再次使用：按疑似窃取处理并吊销整族。"""

    code = "refresh_token_reused"
    http_status = 401


class PasswordUnchangedError(IdentityDomainError):
    """新密码与旧密码相同。"""

    code = "password_unchanged"
    http_status = 422


class InvalidDisplayNameError(IdentityDomainError):
    """显示名称为空或超长。"""

    code = "display_name_invalid"
    http_status = 422
