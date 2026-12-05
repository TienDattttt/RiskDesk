import json
from collections.abc import Iterable
from operator import eq, ge, gt, le, lt
from typing import Literal

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import Float, Unicode, and_, case, delete, func, literal, or_, select, try_cast
from sqlalchemy.orm import Session, aliased

from app.modules.companies.models import Company, FinancialFeature, fiscal_exchange
from app.modules.audit.models import AuditLog
from app.modules.inference.loader import LoadedModel
from app.modules.scores.models import Score
from app.modules.screening.models import ScreeningView
from app.modules.screening.schemas import (
    Direction,
    Exchange,
    BaseFilterRequest,
    FilterCondition,
    FilterRequest,
    RankingPage,
    SavedView,
    ScorePoint,
    ScreeningCompany,
    ScreeningOptions,
    ScreeningSummary,
    Transition,
    ViewCreate,
    ViewPatch,
)


_COMPARISONS = {"gt": gt, "gte": ge, "lt": lt, "lte": le, "eq": eq}
_SORT_COLUMNS = {"score": Score.score, "ticker": Company.ticker, "name": Company.name, "exchange": fiscal_exchange()}


def _validate_features(names: Iterable[str], model: LoadedModel) -> None:
    unknown = sorted(set(names).difference(model.feature_names, {"score"}))
    if unknown:
        labels = ", ".join(repr(name) for name in unknown)
        raise HTTPException(
            status_code=400, detail=f"Unknown feature(s) for model {model.model_version}: {labels}",
        )


def _feature_column(name: str):
    path = literal("$." + json.dumps(name, ensure_ascii=False), type_=Unicode(4000))
    value = func.json_value(FinancialFeature.feature_data, path)
    reported_path = literal("$.reported_ratios." + json.dumps(name, ensure_ascii=False), type_=Unicode(4000))
    reported = func.json_value(FinancialFeature.feature_data, reported_path)
    return func.coalesce(try_cast(func.nullif(value, ""), Float(53)), try_cast(func.nullif(reported, ""), Float(53)))


def _predicate(name: str, condition: FilterCondition):
    column = Score.score if name == "score" else _feature_column(name)
    value = condition.value
    if isinstance(value, list):
        if condition.operator == "between":
            return column.between(value[0], value[1])
        return column.in_(value)
    return _COMPARISONS[condition.operator](column, value)


def _universe(year: int, model: LoadedModel, exchange: Exchange | None = None):
    market = fiscal_exchange()
    query = (
        select(Company, Score.score, market.label("fiscal_exchange"))
        .outerjoin(Score, and_(
            Score.company_id == Company.id,
            Score.fiscal_year == year,
            Score.model_version == model.model_version,
            Score.run_purpose == "production",
        ))
        .outerjoin(FinancialFeature, and_(
            FinancialFeature.company_id == Company.id, FinancialFeature.fiscal_year == year,
        ))
        .where(or_(Score.id.is_not(None), FinancialFeature.id.is_not(None)))
    )
    return query.where(market == exchange) if exchange else query


def _sort(query, column, order: Direction):
    direction = column.asc() if order == "asc" else column.desc()
    if column is Company.ticker:
        return query.order_by(direction)
    return query.order_by(case((column.is_(None), 1), else_=0), direction, Company.ticker)


def _view_response(view: ScreeningView) -> SavedView:
    return SavedView(
        id=view.id, name=view.name, filters=json.loads(view.filters),
        created_at=view.created_at,
    )


def _recent_scores_query(target_ids, year: int, model_version: str):
    min_year = max(1, year - 4)
    target_cte = target_ids.cte("screening_targets")
    ranked = (
        select(
            Score.company_id.label("company_id"),
            Score.fiscal_year.label("fiscal_year"),
            Score.score.label("score"),
            func.row_number()
            .over(
                partition_by=(Score.company_id, Score.fiscal_year),
                order_by=(Score.scored_at.desc(), Score.id.desc()),
            )
            .label("ordinal"),
        )
        .join(target_cte, target_cte.c.company_id == Score.company_id)
        .where(
            Score.fiscal_year.between(min_year, year),
            Score.model_version == model_version,
            Score.run_purpose == "production",
        )
        .cte("screening_recent_scores")
    )
    return (
        select(ranked.c.company_id, ranked.c.fiscal_year, ranked.c.score)
        .where(ranked.c.ordinal == 1)
        .order_by(ranked.c.company_id, ranked.c.fiscal_year.asc())
    )


def _risk_band_predicate(score_model, level: Literal["low", "medium", "high", "unscored"]):
    if level == "unscored":
        return score_model.score.is_(None)
    if level == "high":
        return and_(score_model.score.is_not(None), score_model.score >= score_model.threshold)
    if level == "medium":
        return and_(
            score_model.score.is_not(None),
            score_model.score < score_model.threshold,
            score_model.score >= score_model.threshold * 0.5,
        )
    return and_(score_model.score.is_not(None), score_model.score < score_model.threshold * 0.5)


def _apply_prior_score_filters(
    query,
    year: int,
    model: LoadedModel,
    *,
    from_risk_level: Literal["low", "medium", "high"] | None = None,
    transition: Transition | None = None,
):
    if from_risk_level is None and transition is None:
        return query
    prior_score = aliased(Score)
    query = query.join(
        prior_score,
        and_(
            prior_score.company_id == Company.id,
            prior_score.fiscal_year == year - 1,
            prior_score.model_version == model.model_version,
            prior_score.run_purpose == "production",
        ),
    )
    if from_risk_level is not None:
        query = query.where(_risk_band_predicate(prior_score, from_risk_level))
    if transition == "entered_high":
        query = query.where(
            _risk_band_predicate(Score, "high"),
            and_(prior_score.score.is_not(None), prior_score.score < prior_score.threshold),
        )
    elif transition == "improved_from_high":
        query = query.where(
            and_(Score.score.is_not(None), Score.score < Score.threshold),
            _risk_band_predicate(prior_score, "high"),
        )
    return query


def _summary_query(universe):
    return universe.with_only_columns(
        func.count().label("total"),
        func.sum(case((_risk_band_predicate(Score, "unscored"), 1), else_=0)).label("unscored"),
        func.sum(case((_risk_band_predicate(Score, "high"), 1), else_=0)).label("high"),
        func.sum(case((_risk_band_predicate(Score, "medium"), 1), else_=0)).label("medium"),
        func.sum(case((_risk_band_predicate(Score, "low"), 1), else_=0)).label("low"),
        maintain_column_froms=True,
    )


def _build_company_item(
    *,
    ticker: str,
    name: str,
    exchange: str,
    year: int,
    model_version: str,
    score: float | None,
    features: dict[str, float],
    recent_scores: list[ScorePoint],
) -> ScreeningCompany:
    previous_score = next((pt.score for pt in recent_scores if pt.year == year - 1), None)
    score_delta = (score - previous_score) if (score is not None and previous_score is not None) else None
    return ScreeningCompany(
        ticker=ticker,
        name=name,
        exchange=exchange,
        fiscal_year=year,
        model_version=model_version,
        score=score,
        features=features,
        previous_score=previous_score,
        score_delta=score_delta,
        recent_scores=recent_scores,
    )


class ScreeningService:
    def __init__(self, session: Session, owner_id: int, request_id: str | None = None) -> None:
        self.session = session
        self.owner_id = owner_id
        self.request_id = request_id

    def _audit(self, action: str, view_id: int) -> None:
        self.session.add(AuditLog(action=action, entity_type="screening_view", entity_id=str(view_id),
                                  user_id=self.owner_id, request_id=self.request_id, payload="{}"))

    def options(self, model: LoadedModel) -> ScreeningOptions:
        years = select(FinancialFeature.fiscal_year).union(
            select(Score.fiscal_year).where(
                Score.model_version == model.model_version, Score.run_purpose == "production",
            ),
        ).subquery()
        return ScreeningOptions(
            years=list(self.session.scalars(select(years.c.fiscal_year).order_by(years.c.fiscal_year.desc()))),
            metrics=list(model.feature_names), threshold=model.threshold,
        )

    def _recent_scores_map(self, target_ids, year: int, model: LoadedModel) -> dict[int, list[ScorePoint]]:
        rows = self.session.execute(_recent_scores_query(target_ids, year, model.model_version))
        history: dict[int, list[ScorePoint]] = {}
        for company_id, fiscal_year, score_value in rows:
            history.setdefault(company_id, []).append(ScorePoint(year=fiscal_year, score=score_value))
        return history

    def _companies(self, query, year: int, model: LoadedModel, *, target_ids=None) -> list[ScreeningCompany]:
        feature_names = model.feature_names
        rows = list(self.session.execute(query.add_columns(*(_feature_column(name) for name in feature_names))))
        if not rows:
            return []
        ids_query = (
            target_ids
            if target_ids is not None
            else query.order_by(None).with_only_columns(Company.id.label("company_id"), maintain_column_froms=True)
        )
        history = self._recent_scores_map(ids_query, year, model)
        items = []
        for company, score, exchange, *values in rows:
            features = {name: value for name, value in zip(feature_names, values, strict=True) if value is not None}
            items.append(_build_company_item(
                ticker=company.ticker,
                name=company.name,
                exchange=exchange,
                year=year,
                model_version=model.model_version,
                score=score,
                features=features,
                recent_scores=history.get(company.id, []),
            ))
        return items

    def ranking(
        self, year: int, page: int, page_size: int, sort_by: str, order: Direction, model: LoadedModel,
        exchange: Exchange | None = None, transition: Transition | None = None,
    ) -> RankingPage:
        column = _SORT_COLUMNS.get(sort_by)
        if column is None:
            _validate_features([sort_by], model)
            column = _feature_column(sort_by)

        if transition is not None and year <= 1:
            return RankingPage(items=[], page=page, page_size=page_size, total=0, summary=ScreeningSummary())

        universe = _apply_prior_score_filters(
            _universe(year, model, exchange), year, model, transition=transition,
        )
        summary_row = self.session.execute(_summary_query(universe)).one()
        total = int(summary_row.total or 0)
        summary = ScreeningSummary(
            low=int(summary_row.low or 0),
            medium=int(summary_row.medium or 0),
            high=int(summary_row.high or 0),
            unscored=int(summary_row.unscored or 0),
        )
        query = _sort(universe, column, order).offset((page - 1) * page_size).limit(page_size)
        target_ids = query.with_only_columns(Company.id.label("company_id"), maintain_column_froms=True)
        return RankingPage(
            items=self._companies(query, year, model, target_ids=target_ids),
            page=page,
            page_size=page_size,
            total=total,
            summary=summary,
        )

    def filter(self, body: BaseFilterRequest, model: LoadedModel) -> list[ScreeningCompany]:
        _validate_features(body.conditions, model)
        if (body.from_risk_level is not None or body.transition is not None) and body.year <= 1:
            return []
        combine = and_ if body.logic == "AND" else or_
        predicates = [_predicate(name, condition) for name, condition in body.conditions.items()]
        query = _universe(body.year, model, body.exchange)
        if predicates:
            query = query.where(combine(*predicates))
        if body.risk_level is not None:
            query = query.where(_risk_band_predicate(Score, body.risk_level))
        query = _apply_prior_score_filters(
            query, body.year, model, from_risk_level=body.from_risk_level, transition=body.transition,
        )
        target_ids = query.with_only_columns(Company.id.label("company_id"), maintain_column_froms=True)
        return self._companies(_sort(query, Score.score, "desc"), body.year, model, target_ids=target_ids)

    def _owned_views(self):
        return select(ScreeningView).where(ScreeningView.owner_id == self.owner_id)

    def create_view(self, body: ViewCreate, model: LoadedModel) -> SavedView:
        _validate_features(body.filters.conditions, model)
        view = ScreeningView(name=body.name, filters=body.filters.model_dump_json(exclude_none=True), owner_id=self.owner_id)
        self.session.add(view)
        self.session.flush()
        result = _view_response(view)
        self._audit("view.create", view.id)
        self.session.commit()
        return result

    def list_views(self) -> list[SavedView]:
        views = self.session.scalars(self._owned_views().order_by(ScreeningView.id.desc()))
        return [_view_response(view) for view in views]

    def update_view(self, view_id: int, body: ViewPatch, model: LoadedModel) -> SavedView:
        if body.filters is not None:
            _validate_features(body.filters.conditions, model)
        view = self.session.scalar(
            self._owned_views()
            .where(ScreeningView.id == view_id)
            .with_hint(ScreeningView, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql")
        )
        if view is None:
            raise HTTPException(status_code=404, detail="Screening view not found")
        if body.name is not None:
            view.name = body.name
        if body.filters is not None:
            view.filters = body.filters.model_dump_json(exclude_none=True)
        self.session.flush()
        result = _view_response(view)
        self._audit("view.update", view.id)
        self.session.commit()
        return result

    def run_view(self, view_id: int, model: LoadedModel) -> list[ScreeningCompany]:
        view = self.session.scalar(self._owned_views().where(ScreeningView.id == view_id))
        if view is None:
            raise HTTPException(status_code=404, detail="Screening view not found")
        try:
            body = FilterRequest.model_validate_json(view.filters)
        except ValidationError:
            raise HTTPException(status_code=400, detail="Saved screening view has invalid filters") from None
        return self.filter(body, model)

    def delete_view(self, view_id: int) -> None:
        deleted = self.session.scalar(delete(ScreeningView).where(
            ScreeningView.id == view_id, ScreeningView.owner_id == self.owner_id,
        ).returning(ScreeningView.id))
        if deleted is None:
            raise HTTPException(status_code=404, detail="Screening view not found")
        self._audit("view.delete", deleted)
        self.session.commit()
