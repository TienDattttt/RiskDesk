import json
from datetime import UTC, date, datetime, timedelta

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import and_, case, false, func, or_, select, true
from sqlalchemy.orm import Session

from app.modules.alerts.models import Alert, AlertRule
from app.modules.alerts.schemas import (
    AlertResponse, AlertSummary, InboxFilters, InboxPage, RuleCreate, RulePatch, RuleResponse, RuleType, Scope,
    Severity, WatchlistScope, validate_rule_config,
)
from app.modules.companies.models import Company
from app.modules.audit.models import AuditLog
from app.modules.users.models import User
from app.modules.watchlist.models import Watchlist


def rule_response(rule: AlertRule, watchlist: Watchlist | None = None) -> RuleResponse:
    if rule.watchlist_id is None:
        watchlist_deleted = False
        watchlist_name = None
    else:
        watchlist_name = watchlist.name if watchlist is not None else None
        watchlist_deleted = watchlist is None or not watchlist.is_active
    return RuleResponse(
        id=rule.id,
        name=rule.name,
        rule_type=rule.rule_type,
        config=json.loads(rule.config),
        scope=WatchlistScope(watchlist_id=rule.watchlist_id) if rule.watchlist_id is not None else "all",
        watchlist_deleted=watchlist_deleted,
        watchlist_name=watchlist_name,
        owner_id=rule.owner_id,
        is_active=rule.is_active,
        created_at=rule.created_at,
    )


def alert_response(
    alert: Alert, rule_name: str, ticker: str, company_name: str, *, can_assign: bool = False,
) -> AlertResponse:
    return AlertResponse(
        id=alert.id, rule_id=alert.rule_id, rule_name=rule_name, company_id=alert.company_id,
        ticker=ticker, company_name=company_name, triggered_at=alert.triggered_at, severity=alert.severity,
        payload=json.loads(alert.payload), is_read=alert.is_read, assigned_to=alert.assigned_to,
        can_assign=can_assign, acknowledged_by=alert.acknowledged_by, acknowledged_at=alert.acknowledged_at,
    )


class AlertService:
    def __init__(self, session: Session, user: User, request_id: str | None = None) -> None:
        self.session = session
        self.user = user
        self.request_id = request_id

    def _audit(self, action: str, entity_type: str, entity_id: int, payload: dict | None = None) -> None:
        self.session.add(AuditLog(
            action=action, entity_type=entity_type, entity_id=str(entity_id), user_id=self.user.id,
            request_id=self.request_id, payload=json.dumps(payload or {}),
        ))

    def _watchlist(self, scope: Scope) -> Watchlist | None:
        if scope == "all":
            return None
        watchlist = self.session.scalar(select(Watchlist).where(
            Watchlist.id == scope.watchlist_id,
            Watchlist.owner_id == self.user.id,
            Watchlist.is_active == true(),
        ))
        if watchlist is None:
            raise HTTPException(status_code=404, detail="Watchlist not found")
        return watchlist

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
        watchlist = self._watchlist(body.scope)
        rule = AlertRule(
            owner_id=self.user.id, name=body.name, rule_type=body.rule_type.value,
            config=json.dumps(body.config), watchlist_id=watchlist.id if watchlist is not None else None,
        )
        self.session.add(rule)
        self.session.flush()
        result = rule_response(rule, watchlist)
        self._audit("rule.create", "alert_rule", rule.id, {"rule_type": rule.rule_type})
        self.session.commit()
        return result

    def list_rules(self) -> list[RuleResponse]:
        rows = self.session.execute(
            select(AlertRule, Watchlist)
            .outerjoin(Watchlist, Watchlist.id == AlertRule.watchlist_id)
            .where(AlertRule.owner_id == self.user.id, AlertRule.deleted_at.is_(None))
            .order_by(AlertRule.id.desc())
        )
        return [rule_response(rule, watchlist) for rule, watchlist in rows]

    def patch_rule(self, rule_id: int, body: RulePatch) -> RuleResponse:
        rule = self._rule_for_update(rule_id)
        if body.scope is not None:
            watchlist = self._watchlist(body.scope)
            rule.watchlist_id = watchlist.id if watchlist is not None else None
        else:
            watchlist = self.session.get(Watchlist, rule.watchlist_id) if rule.watchlist_id is not None else None
        if body.scope is not None or body.config is not None:
            config = json.loads(rule.config)
            if body.config is not None:
                config = {**(config if isinstance(config, dict) else {}), **body.config}
            try:
                validate_rule_config(RuleType(rule.rule_type), config, rule.watchlist_id)
            except ValidationError as exc:
                errors = [{"location": ["config", *error["loc"]], "type": error["type"]} for error in exc.errors()]
                raise HTTPException(status_code=422, detail=errors) from None
            except ValueError:
                raise HTTPException(status_code=422, detail="Invalid rule configuration") from None
            rule.config = json.dumps(config)
        if body.is_active is True and rule.watchlist_id is not None and (watchlist is None or not watchlist.is_active):
            raise HTTPException(status_code=409, detail="Cannot enable a rule whose watchlist has been deleted")
        if body.name is not None:
            rule.name = body.name
        if body.is_active is not None:
            rule.is_active = body.is_active
        result = rule_response(rule, watchlist)
        self._audit("rule.update", "alert_rule", rule.id)
        self.session.commit()
        return result

    def delete_rule(self, rule_id: int) -> None:
        rule = self._rule_for_update(rule_id)
        rule.is_active = False
        rule.deleted_at = datetime.now(UTC).replace(tzinfo=None)
        self._audit("rule.delete", "alert_rule", rule.id)
        self.session.commit()

    def _alerts(self, *, owner_only: bool = False):
        visible = AlertRule.owner_id == self.user.id
        if not owner_only:
            visible = or_(visible, Alert.assigned_to == self.user.id)
        return (
            select(Alert, AlertRule.name, AlertRule.owner_id, Company.ticker, Company.name)
            .join(AlertRule, AlertRule.id == Alert.rule_id)
            .join(Company, Company.id == Alert.company_id)
            .where(visible)
        )

    def _row_response(self, row) -> AlertResponse:
        alert, rule_name, rule_owner_id, ticker, company_name = row
        can_assign = self.user.role in ("viewer", "analyst", "admin") and rule_owner_id == self.user.id
        return alert_response(alert, rule_name, ticker, company_name, can_assign=can_assign)

    def summary(self) -> AlertSummary:
        unresolved = Alert.acknowledged_at.is_(None)
        row = self.session.execute(
            self._alerts().with_only_columns(
                func.count().label("total"),
                func.coalesce(func.sum(case((Alert.is_read == false(), 1), else_=0)), 0).label("unread"),
                func.coalesce(func.sum(case((unresolved, 1), else_=0)), 0).label("unresolved"),
                func.coalesce(
                    func.sum(case((and_(unresolved, Alert.severity == Severity.CRITICAL.value), 1), else_=0)),
                    0,
                ).label("critical_unresolved"),
                func.coalesce(
                    func.sum(case((and_(unresolved, Alert.severity == Severity.WARNING.value), 1), else_=0)),
                    0,
                ).label("warning_unresolved"),
                func.coalesce(
                    func.sum(case((and_(unresolved, Alert.severity == Severity.INFO.value), 1), else_=0)),
                    0,
                ).label("info_unresolved"),
                maintain_column_froms=True,
            )
        ).one()
        active_rules = self.session.scalar(
            self._rules()
            .where(AlertRule.is_active == true())
            .with_only_columns(func.count(), maintain_column_froms=True)
        ) or 0
        return AlertSummary(
            total=int(row.total or 0),
            unread=int(row.unread or 0),
            unresolved=int(row.unresolved or 0),
            critical_unresolved=int(row.critical_unresolved or 0),
            warning_unresolved=int(row.warning_unresolved or 0),
            info_unresolved=int(row.info_unresolved or 0),
            active_rules=int(active_rules),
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
        return InboxPage(items=[self._row_response(row) for row in rows], page=filters.page,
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
        alert = row[0]
        changed = not alert.is_read
        if changed:
            alert.is_read = True
        result = self._row_response(row)
        if changed:
            self._audit("alert.read", "alert", alert.id)
            self.session.commit()
        return result

    def acknowledge(self, alert_id: int) -> AlertResponse:
        row = self._alert_for_update(alert_id)
        alert = row[0]
        changed = alert.acknowledged_at is None or not alert.is_read
        if alert.acknowledged_at is None:
            alert.acknowledged_by = self.user.id
            alert.acknowledged_at = datetime.now(UTC).replace(tzinfo=None)
        if not alert.is_read:
            alert.is_read = True
        result = self._row_response(row)
        if changed:
            self._audit("alert.ack", "alert", alert.id)
            self.session.commit()
        return result

    def assign(self, alert_id: int, assignee_id: int | None) -> AlertResponse:
        row = self._alert_for_update(alert_id, owner_only=True)
        if row[0].acknowledged_at is not None:
            raise HTTPException(status_code=409, detail="Cannot assign an acknowledged alert")
        if assignee_id is not None and self.session.scalar(select(User.id).where(
            User.id == assignee_id, User.is_active == true(), User.role.in_(("viewer", "analyst", "admin")),
        )) is None:
            raise HTTPException(status_code=422, detail="Assignee must be an active member or admin")
        row[0].assigned_to = assignee_id
        result = self._row_response(row)
        self._audit("alert.assign", "alert", row[0].id, {"assigned_to": assignee_id})
        self.session.commit()
        return result
