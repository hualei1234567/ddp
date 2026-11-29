"""身份模块的分页类型。

直接复用 ``application.projects.pagination`` 的实现：分页是应用层通用件，
再复制第五份只会让游标语义分叉。项目模块的分页实现以**字符串业务键**为
游标（本模块用 UUID 字符串），语义完全一致，无需重写。
"""

from __future__ import annotations

from app.application.projects.pagination import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    Page,
    decode_cursor,
    encode_cursor,
    normalize_limit,
)

__all__ = [
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "Page",
    "decode_cursor",
    "encode_cursor",
    "normalize_limit",
]
