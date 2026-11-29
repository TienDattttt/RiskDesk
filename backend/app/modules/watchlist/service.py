import json
from collections import defaultdict
from datetime import datetime

from fastapi import HTTPException
from pydantic import TypeAdapter
from sqlalchemy import false, select, true
from sqlalchemy.orm import Session, aliased

from app.db.base import utc_timestamp
from app.modules.alerts.models import Alert, AlertRule
from app.modules.audit.models import AuditLog
from app.modules.companies.models import Company
from app.modules.companies.service import risk_level
from app.modules.scores.models import Score
from app.modules.users.models import User
from app.modules.watchlist.models import Watchlist, WatchlistItem, WatchlistView
from app.modules.watchlist.schemas import (
    ScoreChange,
    ScoreComparison,
    ScoreSnapshot,
    WatchlistAlert,
    WatchlistChanges,
    WatchlistCreate,
    WatchlistDetail,
    WatchlistItemCreate,
    WatchlistItemDetail,
    WatchlistItemPatch,
    WatchlistItemResponse,
    WatchlistPatch,
    WatchlistSummary,
)


_score_snapshots = TypeAdapter(dict[int, ScoreSnapshot | None])


def item_response(item: WatchlistItem, company: Company) -> WatchlistItemResponse:
    return WatchlistItemResponse(
        id=item.id, watchlist_id=item.watchlist_id, company_id=item.company_id,
        ticker=company.ticker, company_name=company.name, note=item.note, status=item.status,
        assigned_to=item.assigned_to, added_at=item.added_at, updated_at=item.updated_at,
    )


def score_snapshot(score: Score | None) -> ScoreSnapshot | None:
    if score is None:
        return None
    return ScoreSnapshot(
        fiscal_year=score.fiscal_year, scored_at=score.scored_at, score=score.score,
        prediction=int(score.prediction), threshold=score.threshold, model_version=score.model_version,
        risk_level=risk_level(score.score, score.threshold),
    )


def compare_scores(
    latest: ScoreSnapshot | None, previous: ScoreSnapshot | None, *, has_baseline: bool,
) -> ScoreComparison:
    current_score = latest.score if latest is not None else None
    previous_score = previous.score if previous is not None else None
    delta = current_score - previous_score if current_score is not None and previous_score is not None else None
    return ScoreComparison(
        latest_score=latest,
        previous_score=previous,
        score_delta=delta,
        score_changed=has_baseline and current_score != previous_score,
        risk_level_changed=latest is not None and previous is not None and latest.risk_level != previous.risk_level,
    )


def latest_score_id(cutoff: datetime):
    return (
        select(Score.id)
        .where(Score.company_id == WatchlistItem.company_id, Score.scored_at <= cutoff)
        .order_by(Score.fiscal_year.desc(), Score.scored_at.desc(), Score.id.desc())
        .limit(1)
        .correlate(WatchlistItem)
        .scalar_subquery()
    )


class WatchlistService:
    def __init__(self, session: Session, user: User, request_id: str | None = None) -> None:
        self.session = session
        self.user = user
        self.request_id = request_id

    def _watchlist(self, watchlist_id: int, *, owner_only: bool = False, lock: bool = False) -> Watchlist:
        if self.user.role == "viewer":
            raise HTTPException(status_code=404, detail="Watchlist not found")
        query = select(Watchlist).where(Watchlist.id == watchlist_id, Watchlist.is_active == true())
        if owner_only or self.user.role != "admin":
            query = query.where(Watchlist.owner_id == self.user.id)
        if lock:
            # Serialize writes and checkpoints for this list, including first views and item inserts.
            query = query.with_hint(Watchlist, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql")
        watchlist = self.session.scalar(query)
        if watchlist is None:
            raise HTTPException(status_code=404, detail="Watchlist not found")
        return watchlist

    def _item(self, watchlist_id: int, company_id: int) -> tuple[WatchlistItem, Company]:
        result = self.session.execute(
            select(WatchlistItem, Company).join(Company, Company.id == WatchlistItem.company_id)
            .where(WatchlistItem.watchlist_id == watchlist_id, WatchlistItem.company_id == company_id)
        ).one_or_none()
        if result is None:
            raise HTTPException(status_code=404, detail="Watchlist item not found")
        item, company = result
        return item, company

    def _validate_assignee(self, user_id: int | None) -> None:
        if user_id is not None and self.session.scalar(
            select(User.id).where(User.id == user_id, User.is_active == true())
        ) is None:
            raise HTTPException(status_code=422, detail="Assignee must be an active user")

    def _commit_mutation(
        self,
        action: str,
        *,
        before: WatchlistSummary | WatchlistItemResponse | None = None,
        after: WatchlistSummary | WatchlistItemResponse | None = None,
    ) -> None:
        entity = after if after is not None else before
        assert entity is not None
        entity_type = "watchlist" if isinstance(entity, WatchlistSummary) else "watchlist_item"
        self.session.add(AuditLog(
            user_id=self.user.id,
            action=f"{entity_type}.{action}",
            entity_type=entity_type,
            entity_id=str(entity.id),
            request_id=self.request_id,
            payload=json.dumps({
                "before": before.model_dump(mode="json") if before is not None else None,
                "after": after.model_dump(mode="json") if after is not None else None,
            }),
        ))
        self.session.commit()

    def list_watchlists(self) -> list[WatchlistSummary]:
        if self.user.role == "viewer":
            return []
        query = select(Watchlist).where(Watchlist.is_active == true()).order_by(Watchlist.id.desc())
        if self.user.role != "admin":
            query = query.where(Watchlist.owner_id == self.user.id)
        return [WatchlistSummary.model_validate(watchlist) for watchlist in self.session.scalars(query)]

    def create(self, body: WatchlistCreate) -> WatchlistSummary:
        watchlist = Watchlist(owner_id=self.user.id, **body.model_dump())
        self.session.add(watchlist)
        self.session.flush()
        result = WatchlistSummary.model_validate(watchlist)
        self._commit_mutation("create", after=result)
        return result

    def update(self, watchlist_id: int, body: WatchlistPatch) -> WatchlistSummary:
        watchlist = self._watchlist(watchlist_id, owner_only=True, lock=True)
        before = WatchlistSummary.model_validate(watchlist)
        for name, value in body.model_dump(exclude_unset=True).items():
            setattr(watchlist, name, value)
        result = WatchlistSummary.model_validate(watchlist)
        self._commit_mutation("update", before=before, after=result)
        return result

    def delete(self, watchlist_id: int) -> None:
        watchlist = self._watchlist(watchlist_id, owner_only=True, lock=True)
        before = WatchlistSummary.model_validate(watchlist)
        watchlist.is_active = False
        self._commit_mutation("delete", before=before, after=WatchlistSummary.model_validate(watchlist))

    def add_item(self, watchlist_id: int, body: WatchlistItemCreate) -> WatchlistItemResponse:
        self._watchlist(watchlist_id, owner_only=True, lock=True)
        company = self.session.scalar(select(Company).where(Company.ticker == body.ticker))
        if company is None:
            raise HTTPException(status_code=404, detail="Company not found")
        if self.session.scalar(select(WatchlistItem.id).where(
            WatchlistItem.watchlist_id == watchlist_id, WatchlistItem.company_id == company.id,
        )) is not None:
            raise HTTPException(status_code=409, detail="Company is already on this watchlist")
        self._validate_assignee(body.assigned_to)
        item = WatchlistItem(
            watchlist_id=watchlist_id, company_id=company.id, **body.model_dump(exclude={"ticker"}, mode="json"),
        )
        self.session.add(item)
        self.session.flush()
        result = item_response(item, company)
        self._commit_mutation("create", after=result)
        return result

    def update_item(self, watchlist_id: int, company_id: int, body: WatchlistItemPatch) -> WatchlistItemResponse:
        self._watchlist(watchlist_id, owner_only=True, lock=True)
        item, company = self._item(watchlist_id, company_id)
        before = item_response(item, company)
        updates = body.model_dump(exclude_unset=True, mode="json")
        if "assigned_to" in updates:
            self._validate_assignee(updates["assigned_to"])
        for name, value in updates.items():
            setattr(item, name, value)
        self.session.flush()
        result = item_response(item, company)
        self._commit_mutation("update", before=before, after=result)
        return result

    def delete_item(self, watchlist_id: int, company_id: int) -> None:
        self._watchlist(watchlist_id, owner_only=True, lock=True)
        item, company = self._item(watchlist_id, company_id)
        before = item_response(item, company)
        self.session.delete(item)
        self._commit_mutation("delete", before=before)

    def _score_rows(self, watchlist_id: int, observed_at: datetime, since: datetime | None):
        latest = aliased(Score)
        previous = aliased(Score)
        baseline_join = previous.id == latest_score_id(since) if since is not None else false()
        return self.session.execute(
            select(WatchlistItem, Company, latest, previous)
            .join(Company, Company.id == WatchlistItem.company_id)
            .outerjoin(latest, latest.id == latest_score_id(observed_at))
            .outerjoin(previous, baseline_join)
            .where(WatchlistItem.watchlist_id == watchlist_id)
            .order_by(Company.ticker)
        )

    def export_rows(
        self, watchlist_id: int,
    ) -> tuple[WatchlistSummary, list[tuple[WatchlistItemResponse, ScoreSnapshot | None]]]:
        watchlist = self._watchlist(watchlist_id)
        observed_at = self.session.scalar(select(utc_timestamp()))
        items = [
            (item_response(item, company), score_snapshot(latest))
            for item, company, latest, _ in self._score_rows(watchlist_id, observed_at, None)
        ]
        return WatchlistSummary.model_validate(watchlist), items

    def _new_alerts(
        self, watchlist_id: int, observed_at: datetime, since: datetime | None,
    ) -> dict[int, list[WatchlistAlert]]:
        window = Alert.triggered_at > since if since is not None else Alert.is_read == false()
        rows = self.session.execute(
            select(Alert, AlertRule.name)
            .with_hint(Alert, "WITH (READCOMMITTEDLOCK)", dialect_name="mssql")
            .join(AlertRule, Alert.rule_id == AlertRule.id)
            .join(WatchlistItem, WatchlistItem.company_id == Alert.company_id)
            .where(WatchlistItem.watchlist_id == watchlist_id, AlertRule.owner_id == self.user.id,
                   Alert.triggered_at <= observed_at, window)
            .order_by(Alert.triggered_at.desc(), Alert.id.desc())
        )
        grouped = defaultdict(list)
        for alert, rule_name in rows:
            grouped[alert.company_id].append(WatchlistAlert(
                id=alert.id, rule_id=alert.rule_id, rule_name=rule_name, severity=alert.severity,
                triggered_at=alert.triggered_at, is_read=alert.is_read, payload=json.loads(alert.payload),
            ))
        return grouped

    def detail(self, watchlist_id: int) -> WatchlistDetail:
        watchlist = self._watchlist(watchlist_id, lock=True)
        view = self.session.get(WatchlistView, (watchlist_id, self.user.id))
        since = view.last_viewed_at if view is not None else None
        previous_scores = _score_snapshots.validate_json(view.score_snapshot) if view is not None else {}
        observed_at = self.session.execute(select(utc_timestamp())).scalar_one()
        alerts = self._new_alerts(watchlist_id, observed_at, since)
        current_scores = {}
        items = []
        for item, company, latest, _ in self._score_rows(watchlist_id, observed_at, None):
            current = score_snapshot(latest)
            current_scores[item.id] = current
            comparison = compare_scores(current, previous_scores.get(item.id), has_baseline=item.id in previous_scores)
            items.append(WatchlistItemDetail(
                **item_response(item, company).model_dump(),
                **comparison.model_dump(),
                new_alerts=alerts.get(company.id, []),
            ))
        result = WatchlistDetail(
            **WatchlistSummary.model_validate(watchlist).model_dump(),
            previous_viewed_at=since,
            viewed_at=observed_at,
            items=items,
        )
        if view is None:
            view = WatchlistView(watchlist_id=watchlist_id, user_id=self.user.id)
            self.session.add(view)
        view.last_viewed_at = observed_at
        view.score_snapshot = _score_snapshots.dump_json(current_scores).decode("utf-8")
        self.session.commit()
        return result

    def changes(self, watchlist_id: int, since: datetime | None) -> WatchlistChanges:
        self._watchlist(watchlist_id)
        view = self.session.get(WatchlistView, (watchlist_id, self.user.id))
        if since is None and view is not None:
            since = view.last_viewed_at
        observed_at = self.session.execute(select(utc_timestamp())).scalar_one()
        items = []
        if since is not None and since < observed_at:
            saved_view = view is not None and since == view.last_viewed_at
            previous_scores = _score_snapshots.validate_json(view.score_snapshot) if saved_view else {}
            historical_cutoff = None if saved_view else since
            for item, company, latest, previous in self._score_rows(watchlist_id, observed_at, historical_cutoff):
                baseline = previous_scores.get(item.id) if saved_view else score_snapshot(previous)
                comparison = compare_scores(
                    score_snapshot(latest), baseline, has_baseline=not saved_view or item.id in previous_scores,
                )
                if comparison.score_changed or comparison.risk_level_changed:
                    items.append(ScoreChange(
                        **comparison.model_dump(), company_id=company.id, ticker=company.ticker, company_name=company.name,
                    ))
        return WatchlistChanges(watchlist_id=watchlist_id, since=since, observed_at=observed_at, items=items)
