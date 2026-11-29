import json
from datetime import UTC, date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select, true
from sqlalchemy.orm import Session

from app.modules.alerts.models import Alert, AlertRule
from app.modules.alerts.schemas import (
    AlertResponse, InboxFilters, InboxPage, RuleCreate, RulePatch, RuleResponse, RuleType, Scope,
    WatchlistScope, validate_rule_config,
)
from app.modules.companies.models import Company
from app.modules.users.models import User
from app.modules.watchlist.models import Watchlist


def rule_response(rule: AlertRule) -> RuleResponse:
    return RuleResponse(
        id=rule.id, name=rule.name, rule_type=rule.rule_type, config=json.loads(rule.config),
        scope=WatchlistScope(watchlist_id=rule.watchlist_id) if rule.watchlist_id is not None else "all",
        owner_id=rule.owner_id, is_active=rule.is_active, created_at=rule.created_at,
    )


def alert_response(alert: Alert, rule_name: str, ticker: str, company_name: str) -> AlertResponse:
    return AlertResponse(
        id=alert.id, rule_id=alert.rule_id, rule_name=rule_name, company_id=alert.company_id,
        ticker=ticker, company_name=company_name, triggered_at=alert.triggered_at, severity=alert.severity,
        payload=json.loads(alert.payload), is_read=alert.is_read, assigned_to=alert.assigned_to,
        acknowledged_by=alert.acknowledged_by, acknowledged_at=alert.acknowledged_at,
    )


class AlertService:
    def __init__(self, session: Session, user: User) -> None:
        self.session = session
        self.user = user

    def _watchlist_id(self, scope: Scope) -> int | None:
        if scope == "all":
            return None
        watchlist_id = self.session.scalar(select(Watchlist.id).where(
            Watchlist.id == scope.watchlist_id,
            Watchlist.owner_id == self.user.id,
            Watchlist.is_active == true(),
        ))
        if watchlist_id is None:
            raise HTTPException(status_code=404, detail="Watchlist not found")
        return watchlist_id

    def _rules(self):
        return select(AlertRule).where(AlertRule.owner_id == self.user.id, AlertRule.deleted_at.is_(None))

    def _rule_for_update(self, rule_id: int) -> AlertRule:
        rule = self.session.scalar(self._rules().where(AlertRule.id == rule_id).with_hint(
            AlertRule, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql",
        ))
        if rule is None:
            raise HTTPException(status_code=404, detail="Alert rule not found")
        return rule

    def create_rule(self, body: RuleCreate) -> RuleResponse:
        rule = AlertRule(
            owner_id=self.user.id, name=body.name, rule_type=body.rule_type.value,
            config=json.dumps(body.config), watchlist_id=self._watchlist_id(body.scope),
        )
        self.session.add(rule)
        self.session.flush()
        result = rule_response(rule)
        self.session.commit()
        return result

    def list_rules(self) -> list[RuleResponse]:
        return [rule_response(rule) for rule in self.session.scalars(self._rules().order_by(AlertRule.id.desc()))]

    def patch_rule(self, rule_id: int, body: RulePatch) -> RuleResponse:
        rule = self._rule_for_update(rule_id)
        if body.scope is not None:
            rule.watchlist_id = self._watchlist_id(body.scope)
        if body.scope is not None or body.config is not None:
            config = json.loads(rule.config)
            if body.config is not None:
                config = {**(config if isinstance(config, dict) else {}), **body.config}
            try:
                validate_rule_config(RuleType(rule.rule_type), config, rule.watchlist_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=f"Invalid rule configuration: {exc}") from exc
            rule.config = json.dumps(config)
        if body.name is not None:
            rule.name = body.name
        if body.is_active is not None:
            rule.is_active = body.is_active
        result = rule_response(rule)
        self.session.commit()
        return result

    def delete_rule(self, rule_id: int) -> None:
        rule = self._rule_for_update(rule_id)
        rule.is_active = False
        rule.deleted_at = datetime.now(UTC).replace(tzinfo=None)
        self.session.commit()

    def _alerts(self, *, owner_only: bool = False):
        visible = AlertRule.owner_id == self.user.id
        if not owner_only:
            visible = or_(visible, Alert.assigned_to == self.user.id)
        return (
            select(Alert, AlertRule.name, Company.ticker, Company.name)
            .join(AlertRule, AlertRule.id == Alert.rule_id)
            .join(Company, Company.id == Alert.company_id)
            .where(visible)
        )

    def inbox(self, filters: InboxFilters) -> InboxPage:
        query = self._alerts()
        if filters.is_read is not None:
            query = query.where(Alert.is_read == filters.is_read)
        if filters.severity is not None:
            query = query.where(Alert.severity == filters.severity.value)
        if filters.company_id is not None:
            query = query.where(Alert.company_id == filters.company_id)
        if filters.date_from is not None:
            query = query.where(Alert.triggered_at >= filters.utc_bound(filters.date_from))
        if isinstance(filters.date_to, datetime):
            query = query.where(Alert.triggered_at <= filters.utc_bound(filters.date_to))
        elif filters.date_to is not None and filters.date_to < date.max:
            query = query.where(Alert.triggered_at < filters.utc_bound(filters.date_to + timedelta(days=1)))
        if filters.unresolved is not None:
            query = query.where(Alert.acknowledged_at.is_(None) if filters.unresolved else Alert.acknowledged_at.is_not(None))

        count = query.with_only_columns(func.count(), maintain_column_froms=True)
        total = self.session.scalar(count) or 0
        rows = self.session.execute(query.order_by(Alert.triggered_at.desc(), Alert.id.desc())
                                    .offset((filters.page - 1) * filters.page_size).limit(filters.page_size))
        return InboxPage(items=[alert_response(*row) for row in rows], page=filters.page,
                         page_size=filters.page_size, total=total)

    def _alert_for_update(self, alert_id: int, *, owner_only: bool = False):
        row = self.session.execute(self._alerts(owner_only=owner_only).where(Alert.id == alert_id).with_hint(
            Alert, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql",
        )).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        return row

    def mark_read(self, alert_id: int) -> AlertResponse:
        row = self._alert_for_update(alert_id)
        row[0].is_read = True
        result = alert_response(*row)
        self.session.commit()
        return result

    def acknowledge(self, alert_id: int) -> AlertResponse:
        alert, rule_name, ticker, company_name = self._alert_for_update(alert_id)
        if alert.acknowledged_at is None:
            alert.acknowledged_by = self.user.id
            alert.acknowledged_at = datetime.now(UTC).replace(tzinfo=None)
        result = alert_response(alert, rule_name, ticker, company_name)
        self.session.commit()
        return result

    def assign(self, alert_id: int, assignee_id: int | None) -> AlertResponse:
        row = self._alert_for_update(alert_id, owner_only=True)
        if assignee_id is not None and self.session.scalar(select(User.id).where(
            User.id == assignee_id, User.is_active == true(), User.role.in_(("viewer", "analyst", "admin")),
        )) is None:
            raise HTTPException(status_code=422, detail="Assignee must be an active user")
        row[0].assigned_to = assignee_id
        result = alert_response(*row)
        self.session.commit()
        return result
