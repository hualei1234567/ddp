"""V61-019：Token 预算持久化配置与告警投递。

三条不变量：
1. 预算配置可创建/读取/更新，**更新必须带 If-Match**（防静默覆盖）；
2. 未配置与"全不限"是两件事（读取未配置返回 404）；
3. 巡检只在 ``EXCEEDED`` 时投递，且同一「项目 + 月份」只投递一次。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from app.application.ops.token_budget_alerts import (
    TOKEN_BUDGET_ALERT_EVENT,
    TokenBudgetAlertSweep,
)
from app.infrastructure.db.models.annotation_ai_token_usage import AiTokenUsage
from app.infrastructure.db.models.collection import OutboxEvent
from app.infrastructure.repositories.token_budget import SqlProjectTokenBudgetRepository
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from tests.api.conftest import ApiIds, make_client

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def _url(project_id: UUID) -> str:
    return f"/api/v1/projects/{project_id}/ops/token-budget/config"


def _seed_usage(factory: sessionmaker[Session], project_id: UUID, tokens: int, actor: UUID) -> None:
    with factory() as session:
        session.add(
            AiTokenUsage(
                id=uuid4(),
                project_id=project_id,
                model_id="ddp-action-vlm",
                model_version="1.2.0",
                prompt_version="p1",
                purpose="PRE_LABEL",
                input_tokens=tokens,
                output_tokens=0,
                cost_estimate=Decimal("0.01"),
                occurred_at=NOW,
                version=1,
                created_at=NOW,
                updated_at=NOW,
                created_by=actor,
                updated_by=actor,
            )
        )
        session.commit()


def test_config_requires_existing_budget_for_read(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """未配置时 404：**没有预算**与**预算全不限**是两件事。"""
    factory, ids = api_db
    response = make_client(factory, ids.owner_a).get(_url(ids.project_a))
    assert response.status_code == 404


def test_create_then_update_requires_if_match(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    factory, ids = api_db
    client = make_client(factory, ids.owner_a)

    created = client.put(
        _url(ids.project_a),
        json={"monthly_tokens": 1_000_000, "warning_ratio": 0.8},
    )
    assert created.status_code == 200, created.text
    assert created.json()["version"] == 1
    assert created.headers["ETag"] == '"1"'

    # 已存在时更新必须带 If-Match，否则 409（防静默覆盖）。
    missing = client.put(_url(ids.project_a), json={"monthly_tokens": 2_000_000})
    assert missing.status_code == 409

    updated = client.put(
        _url(ids.project_a),
        json={"monthly_tokens": 2_000_000},
        headers={"If-Match": '"1"'},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert updated.json()["monthly_tokens"] == 2_000_000

    stale = client.put(
        _url(ids.project_a),
        json={"monthly_tokens": 3_000_000},
        headers={"If-Match": '"1"'},
    )
    assert stale.status_code == 409


def test_config_is_owner_only(api_db: tuple[sessionmaker[Session], ApiIds]) -> None:
    factory, ids = api_db
    for user in (ids.editor_a, ids.viewer_a):
        assert make_client(factory, user).get(_url(ids.project_a)).status_code == 403


def test_sweep_emits_once_per_window(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    """超限时投递一次；同一月份再巡检不重复投递。"""
    factory, ids = api_db
    client = make_client(factory, ids.owner_a)
    _seed_usage(factory, ids.project_a, tokens=2_000_000, actor=ids.owner_a)
    created = client.put(
        _url(ids.project_a),
        json={"monthly_tokens": 1_000_000, "warning_ratio": 0.8},
    )
    assert created.status_code == 200, created.text

    def run_sweep() -> int:
        with factory() as session:
            sweep = TokenBudgetAlertSweep(
                budgets=SqlProjectTokenBudgetRepository(session),
                audit=_Audit(session),
                outbox=_Outbox(session),
                uow=_Uow(session),
                session=session,
            )
            return sweep.run_once(now=NOW).emitted

    assert run_sweep() == 1
    assert run_sweep() == 0  # 同窗口去重

    with factory() as session:
        count = session.scalar(
            select(func.count())
            .select_from(OutboxEvent)
            .where(OutboxEvent.event_type == TOKEN_BUDGET_ALERT_EVENT)
        )
    assert count == 1


def test_sweep_skips_when_within_budget(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    factory, ids = api_db
    client = make_client(factory, ids.owner_a)
    _seed_usage(factory, ids.project_a, tokens=100, actor=ids.owner_a)
    client.put(_url(ids.project_a), json={"monthly_tokens": 1_000_000})

    with factory() as session:
        sweep = TokenBudgetAlertSweep(
            budgets=SqlProjectTokenBudgetRepository(session),
            audit=_Audit(session),
            outbox=_Outbox(session),
            uow=_Uow(session),
            session=session,
        )
        result = sweep.run_once(now=NOW)
    assert result.emitted == 0
    assert result.not_breached == 1


def test_sweep_skips_when_alert_disabled(
    api_db: tuple[sessionmaker[Session], ApiIds],
) -> None:
    factory, ids = api_db
    client = make_client(factory, ids.owner_a)
    _seed_usage(factory, ids.project_a, tokens=2_000_000, actor=ids.owner_a)
    client.put(
        _url(ids.project_a),
        json={"monthly_tokens": 1_000_000, "alert_enabled": False},
    )

    with factory() as session:
        sweep = TokenBudgetAlertSweep(
            budgets=SqlProjectTokenBudgetRepository(session),
            audit=_Audit(session),
            outbox=_Outbox(session),
            uow=_Uow(session),
            session=session,
        )
        result = sweep.run_once(now=NOW)
    assert result.emitted == 0


# --- 最小端口替身（复用真实仓储 + 真实 outbox 表） -------------------------


class _Audit:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record(self, scope, record) -> None:  # noqa: ANN001
        from app.infrastructure.repositories.annotation_audit import (
            SqlAnnotationAuditRepository,
        )

        SqlAnnotationAuditRepository(self._session).record(scope, record)


class _Outbox:
    def __init__(self, session: Session) -> None:
        self._session = session

    def enqueue(self, scope, event) -> None:  # noqa: ANN001
        from app.infrastructure.repositories.annotation_audit import (
            SqlAnnotationOutboxRepository,
        )

        SqlAnnotationOutboxRepository(self._session).enqueue(scope, event)


class _Uow:
    def __init__(self, session: Session) -> None:
        self._session = session

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()
