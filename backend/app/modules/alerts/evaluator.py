import json
import logging
from collections import defaultdict
from decimal import Decimal
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select, true
from sqlalchemy.orm import Session

from app.modules.alerts.models import Alert, AlertRule
from app.modules.alerts.schemas import RuleConfig, RuleType, ScoreChangeConfig, ScoreThresholdConfig, validate_rule_config
from app.modules.companies.service import risk_level
from app.modules.scores.models import Score
from app.modules.users.models import User
from app.modules.watchlist.models import Watchlist, WatchlistItem
from app.modules.watchlist.schemas import validate_nvarchar


logger = logging.getLogger(__name__)


class ScoreValue(NamedTuple):
    score: float
    threshold: float


def _trigger_details(
    rule_type: RuleType, config: RuleConfig, current: ScoreValue | None, previous: ScoreValue | None,
) -> dict[str, float | str | None] | None:
    if rule_type == RuleType.MISSING_DATA:
        return {"score": None} if current is None else None
    if current is None:
        return None

    previous_score = previous.score if previous is not None else None
    if rule_type == RuleType.SCORE_THRESHOLD:
        assert isinstance(config, ScoreThresholdConfig)
        threshold = config.threshold
        if current.score > threshold:
            return {"score": current.score, "previous_score": previous_score, "threshold": threshold}
        return None
    if previous is None:
        return None

    if rule_type == RuleType.SCORE_CHANGE:
        assert isinstance(config, ScoreChangeConfig)
        # Compare decimal score representations so binary rounding cannot make equality exceed the threshold.
        delta = Decimal(str(current.score)) - Decimal(str(previous.score))
        change = delta if config.direction == "increase" else abs(delta)
        if change > Decimal(str(config.threshold)):
            return {"score": current.score, "previous_score": previous.score,
                    "score_delta": float(delta), "threshold": config.threshold}
        return None

    prior_level = risk_level(*previous)
    current_level = risk_level(*current)
    if prior_level == "low" and current_level == "high":
        return {"score": current.score, "previous_score": previous.score,
                "previous_risk_level": prior_level, "risk_level": current_level}
    return None


def evaluate_alert_rules(session: Session, batch_id: str, fiscal_year: int, model_version: str) -> int:
    """Evaluate one completed annual scoring batch in the caller's transaction."""
    batch_id = str(UUID(batch_id))
    if type(fiscal_year) is not int or not 1 <= fiscal_year <= 9999:
        raise ValueError("fiscal_year must be an integer from 1 to 9999")
    if not model_version.strip():
        raise ValueError("model_version is required")
    validate_nvarchar(model_version, max_units=50)

    # Lock active rules while evaluating so concurrent retries and rule edits use a consistent configuration.
    rules = session.scalars(
        select(AlertRule).join(User, User.id == AlertRule.owner_id).where(
            AlertRule.is_active == true(), AlertRule.deleted_at.is_(None),
            User.is_active == true(), AlertRule.rule_type.in_(list(RuleType)),
        ).order_by(AlertRule.id).with_hint(AlertRule, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql")
    ).all()
    if not rules:
        return 0

    scores = defaultdict(dict)
    for company_id, year, score, threshold in session.execute(
        select(Score.company_id, Score.fiscal_year, Score.score, Score.threshold).where(
            Score.fiscal_year.in_((fiscal_year, fiscal_year - 1)), Score.model_version == model_version,
        )
    ):
        scores[year][company_id] = ScoreValue(score, threshold)
    current, previous = scores[fiscal_year], scores[fiscal_year - 1]

    watchlist_companies = defaultdict(set)
    for watchlist_id, owner_id, company_id in session.execute(
        select(Watchlist.id, Watchlist.owner_id, WatchlistItem.company_id)
        .join(WatchlistItem, WatchlistItem.watchlist_id == Watchlist.id)
        .where(Watchlist.is_active == true(), select(AlertRule.id).where(
            AlertRule.watchlist_id == Watchlist.id, AlertRule.owner_id == Watchlist.owner_id,
            AlertRule.is_active == true(), AlertRule.deleted_at.is_(None),
        ).exists())
    ):
        watchlist_companies[watchlist_id, owner_id].add(company_id)

    existing = set(session.execute(select(Alert.rule_id, Alert.company_id).where(Alert.batch_id == batch_id)))
    created = 0
    for rule in rules:
        try:
            rule_type = RuleType(rule.rule_type)
            config = validate_rule_config(rule_type, json.loads(rule.config), rule.watchlist_id)
        except ValueError:
            logger.warning("Skipping invalid alert rule %s", rule.id)
            continue

        companies = current if rule.watchlist_id is None else watchlist_companies.get((rule.watchlist_id, rule.owner_id), ())
        for company_id in companies:
            if (rule.id, company_id) in existing:
                continue
            details = _trigger_details(rule_type, config, current.get(company_id), previous.get(company_id))
            if details is None:
                continue
            session.add(Alert(
                rule_id=rule.id, company_id=company_id, batch_id=batch_id, severity=config.severity.value,
                payload=json.dumps({"rule_type": rule_type.value, "fiscal_year": fiscal_year,
                                    "model_version": model_version, **details}),
            ))
            created += 1
    session.flush()
    return created
