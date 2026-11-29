import json
from collections import Counter
from collections.abc import Iterable
from sys import float_info

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.modules.analytics.altman import altman_z
from app.modules.analytics.schemas import (
    AnalyticsCompanyPoint, AnalyticsYear, CompanyAnalytics, CompanyFinancialYear, ExchangeYear,
    HistogramBin, MarketAnalytics, ReportedFinancials,
)
from app.modules.companies.models import Company, FinancialFeature
from app.modules.companies.schemas import CompanySummary
from app.modules.portfolio.service import annual_scores
from app.modules.scores.models import Score


ENTITY_TYPES = {"non_financial", "bank", "insurance", "securities", "unknown"}
AMOUNTS = set(ReportedFinancials.model_fields) - {"entity_type", "exchange"}


def _financials(payload: str | None) -> ReportedFinancials | None:
    if not payload:
        return None
    features = json.loads(payload)
    reported = features.get("reported_financials") if isinstance(features, dict) else None
    if not isinstance(reported, dict):
        return None
    amounts = {
        key: value for key in AMOUNTS
        if type(value := reported.get(key)) in (int, float) and abs(value) <= float_info.max
    }
    entity = reported.get("entity_type")
    exchange = reported.get("exchange")
    return ReportedFinancials(
        **amounts, entity_type=entity if isinstance(entity, str) and entity in ENTITY_TYPES else "unknown",
        exchange=exchange if exchange in ("HOSE", "HNX") else None,
    )


def score_histogram(scores: Iterable[float | None]) -> list[HistogramBin]:
    counts = Counter(min(int(value * 10), 9) for value in scores if value is not None and 0 <= value <= 1)
    return [HistogramBin(lower=index / 10, upper=(index + 1) / 10, count=counts[index]) for index in range(10)]


def _years(session: Session, company_id: int | None = None) -> list[int]:
    financial_years = select(FinancialFeature.fiscal_year)
    score_years = select(Score.fiscal_year)
    if company_id is not None:
        financial_years = financial_years.where(FinancialFeature.company_id == company_id)
        score_years = score_years.where(Score.company_id == company_id)
    years = financial_years.union(score_years).subquery()
    return list(session.scalars(select(years.c.fiscal_year).order_by(years.c.fiscal_year.desc())))


def _rows(session: Session, start: int, end: int, company_id: int | None = None):
    scores = annual_scores(start, end)
    reports = select(FinancialFeature.company_id, FinancialFeature.fiscal_year).where(
        FinancialFeature.fiscal_year.between(start, end),
    )
    score_keys = select(scores.c.company_id, scores.c.fiscal_year)
    if company_id is not None:
        reports = reports.where(FinancialFeature.company_id == company_id)
        score_keys = score_keys.where(scores.c.company_id == company_id)
    keys = reports.union(score_keys).subquery()
    return session.execute(
        select(
            Company.ticker, Company.name, Company.exchange, keys.c.fiscal_year, FinancialFeature.feature_data,
            scores.c.score, scores.c.risk_level, scores.c.model_version,
        )
        .select_from(keys)
        .join(Company, Company.id == keys.c.company_id)
        .outerjoin(FinancialFeature, and_(
            FinancialFeature.company_id == keys.c.company_id, FinancialFeature.fiscal_year == keys.c.fiscal_year,
        ))
        .outerjoin(scores, and_(
            scores.c.company_id == keys.c.company_id, scores.c.fiscal_year == keys.c.fiscal_year,
        ))
        .order_by(keys.c.fiscal_year, Company.ticker),
    )


def market_analytics(session: Session, year: int | None, years: int, exchange: str | None) -> MarketAnalytics:
    available = _years(session)
    end = year if year is not None else next(iter(available), None)
    if end is None:
        return MarketAnalytics(year=None, available_years=[], timeline=[], exchange_history=[], histogram=score_histogram(()), companies=[])

    start = max(1, end - years + 1)
    annual = {fiscal_year: Counter() for fiscal_year in range(start, end + 1)}
    exchanges: dict[tuple[int, str], Counter] = {}
    companies = []

    for ticker, name, default_exchange, fiscal_year, payload, score, risk, version in _rows(session, start, end):
        financials = _financials(payload)
        market = (financials.exchange if financials else None) or default_exchange
        if exchange is not None and exchange != market:
            continue

        result = altman_z(financials)
        counts = annual[fiscal_year]
        counts["companies"] += 1
        counts["reported"] += financials is not None
        if score is not None:
            counts["scored"] += 1
            counts[risk] += 1
            group = exchanges.setdefault((fiscal_year, market), Counter())
            group["scored"] += 1
            group["high"] += risk == "high"
        if result.zone:
            counts["altman_scored"] += 1
            counts["altman_" + result.zone] += 1
        if fiscal_year == end:
            companies.append(AnalyticsCompanyPoint(
                ticker=ticker, name=name, exchange=market, ml_score=score, risk_level=risk, model_version=version,
                altman_z=result.value, altman_zone=result.zone,
            ))

    timeline = [
        AnalyticsYear(year=fiscal_year, **{key: counts[key] for key in AnalyticsYear.model_fields if key != "year"})
        for fiscal_year, counts in annual.items()
    ]
    exchange_history = [
        ExchangeYear(year=fiscal_year, exchange=market, scored=counts["scored"], high=counts["high"])
        for (fiscal_year, market), counts in sorted(exchanges.items())
    ]
    return MarketAnalytics(
        year=end, available_years=available, timeline=timeline, exchange_history=exchange_history,
        histogram=score_histogram(company.ml_score for company in companies), companies=companies,
    )


def company_analytics(session: Session, ticker: str, years: int, year: int | None) -> CompanyAnalytics:
    company = session.scalar(select(Company).where(Company.ticker == ticker.strip().upper()))
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    available = _years(session, company.id) if year is None else []
    end = year if year is not None else next(iter(available), None)
    history = []
    if end is not None:
        for _, _, _, fiscal_year, payload, score, risk, version in _rows(
            session, max(1, end - years + 1), end, company.id,
        ):
            financials = _financials(payload)
            history.append(CompanyFinancialYear(
                year=fiscal_year, financials=financials, ml_score=score, risk_level=risk,
                model_version=version, altman=altman_z(financials),
            ))
    return CompanyAnalytics(company=CompanySummary.model_validate(company), years=history)
