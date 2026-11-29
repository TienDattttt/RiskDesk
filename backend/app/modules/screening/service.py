import json
from collections.abc import Iterable
from operator import eq, ge, gt, le, lt

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import Float, Unicode, and_, case, delete, func, literal, or_, select, try_cast
from sqlalchemy.orm import Session

from app.modules.companies.models import Company, FinancialFeature, fiscal_exchange
from app.modules.inference.loader import LoadedModel
from app.modules.scores.models import Score
from app.modules.screening.models import ScreeningView
from app.modules.screening.schemas import (
    Direction,
    Exchange,
    FilterCondition,
    FilterRequest,
    RankingPage,
    ScreeningOptions,
    SavedView,
    ScreeningCompany,
    ViewCreate,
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
            Score.company_id == Company.id, Score.fiscal_year == year, Score.model_version == model.model_version,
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


class ScreeningService:
    def __init__(self, session: Session, owner_id: int) -> None:
        self.session = session
        self.owner_id = owner_id

    def options(self, model: LoadedModel) -> ScreeningOptions:
        years = select(FinancialFeature.fiscal_year).union(
            select(Score.fiscal_year).where(Score.model_version == model.model_version),
        ).subquery()
        return ScreeningOptions(
            years=list(self.session.scalars(select(years.c.fiscal_year).order_by(years.c.fiscal_year.desc()))),
            metrics=list(model.feature_names), threshold=model.threshold,
        )

    def _companies(self, query, year: int, model: LoadedModel) -> list[ScreeningCompany]:
        feature_names = model.feature_names
        query = query.add_columns(*(_feature_column(name) for name in feature_names))
        items = []
        for company, score, exchange, *values in self.session.execute(query):
            features = {name: value for name, value in zip(feature_names, values, strict=True) if value is not None}
            items.append(ScreeningCompany(
                ticker=company.ticker, name=company.name, exchange=exchange,
                fiscal_year=year, model_version=model.model_version, score=score, features=features,
            ))
        return items

    def ranking(
        self, year: int, page: int, page_size: int, sort_by: str, order: Direction, model: LoadedModel,
        exchange: Exchange | None = None,
    ) -> RankingPage:
        column = _SORT_COLUMNS.get(sort_by)
        if column is None:
            _validate_features([sort_by], model)
            column = _feature_column(sort_by)

        universe = _universe(year, model, exchange)
        total = self.session.execute(universe.with_only_columns(func.count(), maintain_column_froms=True)).scalar_one()
        query = _sort(universe, column, order).offset((page - 1) * page_size).limit(page_size)
        return RankingPage(items=self._companies(query, year, model), page=page, page_size=page_size, total=total)

    def filter(self, body: FilterRequest, model: LoadedModel) -> list[ScreeningCompany]:
        _validate_features(body.conditions, model)
        combine = and_ if body.logic == "AND" else or_
        predicates = [_predicate(name, condition) for name, condition in body.conditions.items()]
        query = _universe(body.year, model, body.exchange)
        if predicates:
            query = query.where(combine(*predicates))
        return self._companies(_sort(query, Score.score, "desc"), body.year, model)

    def _owned_views(self):
        return select(ScreeningView).where(ScreeningView.owner_id == self.owner_id)

    def create_view(self, body: ViewCreate, model: LoadedModel) -> SavedView:
        _validate_features(body.filters.conditions, model)
        view = ScreeningView(name=body.name, filters=body.filters.model_dump_json(exclude_none=True), owner_id=self.owner_id)
        self.session.add(view)
        self.session.flush()
        result = _view_response(view)
        self.session.commit()
        return result

    def list_views(self) -> list[SavedView]:
        views = self.session.scalars(self._owned_views().order_by(ScreeningView.id.desc()))
        return [_view_response(view) for view in views]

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
        self.session.commit()
