import json
from collections import Counter
from collections.abc import Iterable
from sys import float_info

from fastapi import HTTPException
from sqlalchemy import and_, false, select
from sqlalchemy.orm import Session

from app.modules.analytics.altman import altman_z
from app.modules.analytics.regulatory import evaluate_vn_regulatory_flags
from app.modules.analytics.schemas import (
    AnalyticsCompanyPoint, AnalyticsYear, CompanyAnalytics, CompanyFinancialYear, ExchangeYear,
    HistogramBin, MarketAnalytics, ReportedFinancials,
)
from app.modules.companies.models import Company, FinancialFeature
from app.modules.companies.schemas import CompanySummary
from app.modules.model_versions.registry import VN_DISTRESS, get_production_version
from app.modules.portfolio.service import annual_scores
from app.modules.scores.models import Score


def _resolve_model_info(
    session: Session, model_version: str | None, ml_threshold: float | None = None,
) -> tuple[str | None, float | None]:
    if model_version is not None:
        if ml_threshold is not None:
            return model_version, ml_threshold
        active = get_production_version(session, family=VN_DISTRESS)
        if active is not None and active.version == model_version:
            return model_version, active.threshold
        return model_version, None
    active = get_production_version(session, family=VN_DISTRESS)
    if active is not None:
        return active.version, active.threshold
    return None, ml_threshold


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


def _years(session: Session, company_id: int | None = None, *, model_version: str | None = None) -> list[int]:
    financial_years = select(FinancialFeature.fiscal_year)
    if model_version is not None:
        score_years = select(Score.fiscal_year).where(
            Score.model_version == model_version, Score.run_purpose == "production",
        )
    else:
        score_years = select(Score.fiscal_year).where(false())
    if company_id is not None:
        financial_years = financial_years.where(FinancialFeature.company_id == company_id)
        score_years = score_years.where(Score.company_id == company_id)
    years = financial_years.union(score_years).subquery()
    return list(session.scalars(select(years.c.fiscal_year).order_by(years.c.fiscal_year.desc())))


def _rows(
    session: Session, start: int, end: int, company_id: int | None = None, *, model_version: str | None = None,
):
    scores = annual_scores(start, end, model_version=model_version)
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
            scores.c.score, scores.c.risk_level, scores.c.model_version, scores.c.threshold,
            scores.c.current_interest_shortfall,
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


def market_analytics(
    session: Session,
    year: int | None,
    years: int,
    exchange: str | None,
    *,
    model_version: str | None = None,
    ml_threshold: float | None = None,
) -> MarketAnalytics:
    active_version, active_threshold = _resolve_model_info(session, model_version, ml_threshold)
    available = _years(session, model_version=active_version)
    end = year if year is not None else next(iter(available), None)
    if end is None:
        return MarketAnalytics(
            year=None, available_years=[], timeline=[], exchange_history=[],
            histogram=score_histogram(()), companies=[],
            ml_threshold=active_threshold, model_version=active_version,
        )

    start = max(1, end - years + 1)
    annual = {fiscal_year: Counter() for fiscal_year in range(start, end + 1)}
    exchanges: dict[tuple[int, str], Counter] = {}
    companies = []

    for ticker, name, default_exchange, fiscal_year, payload, score, risk, version, _threshold, _shortfall in _rows(
        session, start, end, model_version=active_version,
    ):
        financials = _financials(payload)
        market = (financials.exchange if financials else None) or default_exchange
        # Always populate both HOSE and HNX exchange history before applying the optional exchange filter.
        if score is not None:
            group = exchanges.setdefault((fiscal_year, market), Counter())
            group["scored"] += 1
            group["high"] += risk == "high"
        if exchange is not None and exchange != market:
            continue

        result = altman_z(financials)
        counts = annual[fiscal_year]
        counts["companies"] += 1
        counts["reported"] += financials is not None
        if score is not None:
            counts["scored"] += 1
            counts[risk] += 1
        if result.zone:
            counts["altman_scored"] += 1
            counts["altman_" + result.zone] += 1
        if fiscal_year == end:
            companies.append(AnalyticsCompanyPoint(
                ticker=ticker, name=name, exchange=market, ml_score=score, risk_level=risk, model_version=version,
                altman_z=result.value, altman_zone=result.zone,
                entity_type=financials.entity_type if financials is not None else None,
                altman_status=result.status,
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
        ml_threshold=active_threshold, model_version=active_version,
    )


def company_analytics(
    session: Session, ticker: str, years: int, year: int | None, *, model_version: str | None = None,
) -> CompanyAnalytics:
    normalized = ticker.strip().upper()
    if not normalized or len(normalized) > 20:
        raise HTTPException(status_code=404, detail="Company not found")
    company = session.scalar(select(Company).where(Company.ticker == normalized))
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    active_version, _ = _resolve_model_info(session, model_version)
    available = _years(session, company.id, model_version=active_version) if year is None else []
    end = year if year is not None else next(iter(available), None)
    history: list[CompanyFinancialYear] = []
    all_financials: list[tuple[int, ReportedFinancials | None]] = []
    if end is not None:
        start_window = max(1, end - years + 1)
        # Load lookback years prior to the requested window so 3-year consecutive loss detection works even when years=2.
        start_fetch = min(max(1, end - max(years, 3) + 1), max(1, start_window - 2))
        fetched = []
        for _, _, _, fiscal_year, payload, score, risk, version, threshold, shortfall in _rows(
            session, start_fetch, end, company.id, model_version=active_version,
        ):
            financials = _financials(payload)
            all_financials.append((fiscal_year, financials))
            if fiscal_year >= start_window:
                fetched.append((fiscal_year, financials, score, risk, version, threshold, shortfall))
        for fiscal_year, financials, score, risk, version, threshold, shortfall in fetched:
            history.append(CompanyFinancialYear(
                year=fiscal_year, financials=financials, ml_score=score, risk_level=risk,
                model_version=version, threshold=threshold, current_interest_shortfall=shortfall,
                altman=altman_z(financials),
                regulatory_flags=evaluate_vn_regulatory_flags(all_financials, target_year=fiscal_year),
            ))
    return CompanyAnalytics(
        company=CompanySummary.model_validate(company),
        years=history,
        regulatory=evaluate_vn_regulatory_flags(all_financials, target_year=end),
    )
