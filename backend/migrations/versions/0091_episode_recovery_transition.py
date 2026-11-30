"""Episode 隔离恢复状态迁移（迁移 0091，V61-016）。

Revision ID: 0091
Revises: 0090
Create Date: 2026-11-30

背景
----
``INVALIDATED`` 此前是**不可逆终态**：一次误判（血缘冲突、上游数据修正、
人工操作）就让 Episode 永久不可用。数据与血缘其实都还在，只是被排除在
可用集合之外。

本迁移允许 ``INVALIDATED → PENDING`` 的 ``recover`` 动作（V61-016），
恢复必须带原因并留审计；恢复后重新走流水线。

为什么重装守卫而不是只改代码
----------------------------
Episode 的状态迁移由数据库触发器兜底（迁移 0010 安装），触发器白名单由
``domain/episodes/state_machines.episode_transition_pairs()`` 生成。
领域规则改了而触发器不重装，运行期会得到 ``CHECK constraint failed``——
应用层放行、库层拒绝，表现为"接口 500 但单测全绿"。

为什么不回到原状态
------------------
失效可能发生在任何阶段，原状态已不可知。回到 ``PENDING`` 让流水线重新判定，
避免恢复成一个数据其实不满足的状态（那比不恢复更危险）。

回滚
----
重装守卫即可：``recover`` 迁移对从白名单移除后，``INVALIDATED`` 重新变为
不可逆终态。已恢复的 Episode 保持 ``PENDING``（它们是合法状态），
不需要也不应该回退数据。
"""

from __future__ import annotations

from alembic import op
from app.infrastructure.db.episode_guards import (
    drop_episode_state_guards,
    install_episode_state_guards,
)

revision = "0091"
down_revision = "0090"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 先删后建：触发器是 ``CREATE TRIGGER``，重复创建会失败。
    drop_episode_state_guards(op.get_bind())
    install_episode_state_guards(op.get_bind())


def downgrade() -> None:
    # 回滚同样重装：领域规则回到不含 ``recover`` 的版本后，
    # 触发器白名单随之收窄。
    drop_episode_state_guards(op.get_bind())
    install_episode_state_guards(op.get_bind())
