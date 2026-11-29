import json
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import isfinite
from statistics import mean

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.modules.companies.models import Company, FinancialFeature, fiscal_exchange
from app.modules.companies.schemas import (
    AnnualScore,
    CompanyList,
    CompanyProfile,
    CompanySummary,
    Contribution,
    FinancialPoint,
    FinancialTrend,
    PeerCompany,
    PeerComparison,
    PeerMetric,
    PeerScore,
    RiskLevel,
    ScoreBreakdown,
    ScoreHistory,
    SizeGroup,
)
from app.modules.scores.models import Score


def risk_level(score: float, threshold: float) -> RiskLevel:
    if score >= threshold:
        return "high"
    if score >= threshold / 2:
        return "medium"
    return "low"


def percentile(lower: int, equal: int, population: int) -> float:
    if population <= 1:
        return 50.0
    return 100 * (lower + (equal - 1) / 2) / (population - 1)


def _percentile_in(value: float, ordered_values: list[float]) -> float:
    lower = bisect_left(ordered_values, value)
    equal = bisect_right(ordered_values, value) - lower
    return percentile(lower, equal, len(ordered_values))


def _size_group(value: float) -> SizeGroup:
    if value < 100 / 3:
        return "small"
    if value < 200 / 3:
        return "medium"
    return "large"


def _payload(raw: str | None) -> object:
    return json.loads(raw) if raw is not None else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        parsed = float(value)
    except (ValueError, OverflowError):
        return None
    return parsed if isfinite(parsed) else None


def _features(raw: str) -> dict:
    data = _payload(raw)
    return data if isinstance(data, dict) else {}


def _financial_values(data: dict) -> dict[str, float]:
    reported = data.get("reported_ratios")
    values = {
        key: value for key, entry in reported.items()
        if (value := _number(entry)) is not None
    } if isinstance(reported, dict) else {}
    values.update({key: value for key, entry in data.items() if key != "industry" and (value := _number(entry)) is not None})
    return values


def _contributions(raw: str | None) -> list[Contribution]:
    data = _payload(raw)
    if isinstance(data, dict):
        for key in ("feature_contributions", "contributions", "shap_values", "coefficients"):
            if key in data:
                data = data[key]
                break
    if isinstance(data, dict):
        entries = data.items()
    elif isinstance(data, list):
        entries = ((item.get("feature"), item.get("contribution")) for item in data if isinstance(item, dict))
    else:
        return []
    contributions = [
        Contribution(feature=feature, contribution=value)
        for feature, raw_value in entries
        if isinstance(feature, str) and feature and (value := _number(raw_value)) is not None
    ]
    return sorted(contributions, key=lambda item: (-abs(item.contribution), item.feature))


def _annual_score(score: Score) -> AnnualScore:
    return AnnualScore(
        fiscal_year=score.fiscal_year, score=score.score, prediction=1 if score.prediction else 0,
        threshold=score.threshold, risk_level=risk_level(score.score, score.threshold),
        model_version=score.model_version,
    )


@dataclass
class _Financials:
    company: Company
    exchange: str
    assets: float | None
    industry: str | None
    values: dict[str, float]

    @classmethod
    def from_row(cls, company: Company, raw: str, exchange: str) -> "_Financials":
        data = _features(raw)
        industry = data.get("industry")
        values = _financial_values(data)
        assets = values.get("total_assets")
        return cls(
            company=company, exchange=exchange, assets=assets if assets is not None and assets > 0 else None,
            industry=(industry.strip() or None) if isinstance(industry, str) else None,
            values=values,
        )


def _peer_metric(value: float, peer_values: list[float], industry_values: list[float]) -> PeerMetric:
    return PeerMetric(
        value=value,
        peer_average=mean(peer_values) if peer_values else None,
        industry_average=mean(industry_values) if industry_values else None,
        percentile=_percentile_in(value, sorted([value, *peer_values])) if peer_values else None,
        peer_count=len(peer_values),
    )


class CompanyService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_companies(
        self, page: int, page_size: int, exchange: str | None, search: str | None,
    ) -> CompanyList:
        filters = []
        if exchange:
            filters.append(Company.exchange == exchange.strip().upper())
        if search and (term := search.strip()):
            literal = term.replace("!", "!!").replace("%", "!%").replace("_", "!_").replace("[", "![")
            pattern = f"%{literal}%"
            filters.append(or_(Company.ticker.ilike(pattern, escape="!"), Company.name.ilike(pattern, escape="!")))
        total = self.session.scalar(select(func.count()).select_from(Company).where(*filters))
        companies = self.session.scalars(
            select(Company).where(*filters).order_by(Company.ticker)
            .offset((page - 1) * page_size).limit(page_size)
        )
        return CompanyList(
            items=[CompanySummary.model_validate(company) for company in companies],
            page=page, page_size=page_size, total=total,
        )

    def _company(self, ticker: str) -> Company:
        ticker = ticker.strip().upper()
        company = self.session.scalar(select(Company).where(Company.ticker == ticker))
        if company is None:
            raise HTTPException(status_code=404, detail=f"Company {ticker} not found")
        return company

    def _score(self, company: Company, year: int | None = None) -> Score | None:
        query = select(Score).where(Score.company_id == company.id)
        if year is not None:
            query = query.where(Score.fiscal_year == year)
        return self.session.scalar(
            query.order_by(Score.fiscal_year.desc(), Score.scored_at.desc(), Score.id.desc()).limit(1)
        )

    def profile(self, ticker: str) -> CompanyProfile:
        company = self._company(ticker)
        summary = CompanySummary.model_validate(company).model_dump()
        score = self._score(company)
        if score is None:
            return CompanyProfile(**summary)
        lower, equal, population = self.session.execute(
            select(
                func.count(case((Score.score < score.score, 1))),
                func.count(case((Score.score == score.score, 1))),
                func.count(),
            ).where(Score.fiscal_year == score.fiscal_year, Score.model_version == score.model_version)
        ).one()
        return CompanyProfile(
            **summary, **_annual_score(score).model_dump(), percentile=percentile(lower, equal, population),
        )

    def score_history(self, ticker: str, years: int) -> ScoreHistory:
        return self._score_history(self._company(ticker), years)

    def _score_history(self, company: Company, years: int, latest: Score | None = None) -> ScoreHistory:
        scope = [Score.company_id == company.id]
        if latest is not None:
            scope.extend((Score.fiscal_year < latest.fiscal_year, Score.fiscal_year >= latest.fiscal_year - (years - 1)))
        ranked = (
            select(
                Score.id,
                func.max(Score.fiscal_year).over().label("latest_year"),
                func.row_number().over(
                    partition_by=Score.fiscal_year, order_by=(Score.scored_at.desc(), Score.id.desc()),
                ).label("ordinal"),
            ).where(*scope).subquery()
        )
        scores = self.session.scalars(
            select(Score).join(ranked, Score.id == ranked.c.id)
            .where(ranked.c.ordinal == 1, Score.fiscal_year >= ranked.c.latest_year - (years - 1))
            .order_by(Score.fiscal_year)
        )
        items = [_annual_score(score) for score in scores]
        if latest is not None:
            items.append(_annual_score(latest))
        return ScoreHistory(ticker=company.ticker, items=items)

    def score_breakdown(self, ticker: str, year: int | None) -> ScoreBreakdown:
        company = self._company(ticker)
        return self._breakdown(self._require_score(company, year), company.ticker)

    def _require_score(self, company: Company, year: int | None = None) -> Score:
        score = self._score(company, year)
        if score is None:
            period = f" for fiscal year {year}" if year is not None else ""
            raise HTTPException(status_code=404, detail=f"No score found for company {company.ticker}{period}")
        return score

    def _breakdown(self, score: Score, ticker: str) -> ScoreBreakdown:
        return ScoreBreakdown(
            ticker=ticker, **_annual_score(score).model_dump(), contributions=_contributions(score.breakdown),
        )

    def report_snapshot(
        self, ticker: str, years: int, year: int | None = None,
    ) -> tuple[Company, ScoreBreakdown, ScoreHistory, PeerComparison | None]:
        company = self._company(ticker)
        score = self._require_score(company, year)
        return (
            company, self._breakdown(score, company.ticker), self._score_history(company, years, score),
            self._peers(company, score.fiscal_year, score=score),
        )

    def model_inputs(self, company_id: int, fiscal_year: int) -> dict[str, float]:
        raw = self.session.scalar(select(FinancialFeature.feature_data).where(
            FinancialFeature.company_id == company_id, FinancialFeature.fiscal_year == fiscal_year,
        ))
        return {
            name: value for name, entry in _features(raw).items() if (value := _number(entry)) is not None
        } if raw is not None else {}

    def financial_trend(self, ticker: str, metric: str, years: int) -> FinancialTrend:
        company = self._company(ticker)
        latest_year = select(func.max(FinancialFeature.fiscal_year)).where(
            FinancialFeature.company_id == company.id,
        ).scalar_subquery()
        rows = self.session.execute(
            select(FinancialFeature.fiscal_year, FinancialFeature.feature_data)
            .where(FinancialFeature.company_id == company.id, FinancialFeature.fiscal_year >= latest_year - (years - 1))
            .order_by(FinancialFeature.fiscal_year)
        )
        return FinancialTrend(ticker=company.ticker, metric=metric, items=[
            FinancialPoint(fiscal_year=year, value=_financial_values(_features(raw)).get(metric)) for year, raw in rows
        ])

    def peers(self, ticker: str, year: int | None) -> PeerComparison:
        company = self._company(ticker)
        if year is None:
            year = self.session.scalar(
                select(func.max(FinancialFeature.fiscal_year)).where(FinancialFeature.company_id == company.id)
            )
        comparison = self._peers(company, year)
        if comparison is None:
            period = f" for fiscal year {year}" if year is not None else ""
            raise HTTPException(status_code=404, detail=f"No financial data found for company {company.ticker}{period}")
        return comparison

    def _peers(self, company: Company, year: int | None, *, score: Score | None = None) -> PeerComparison | None:
        subject_report = aliased(FinancialFeature)
        subject_market = (
            select(fiscal_exchange(company.exchange, subject_report.feature_data))
            .where(subject_report.company_id == company.id, subject_report.fiscal_year == year)
            .scalar_subquery()
        )
        market = fiscal_exchange()
        rows = self.session.execute(
            select(Company, FinancialFeature.feature_data, market)
            .join(FinancialFeature, FinancialFeature.company_id == Company.id)
            .where(market == subject_market, FinancialFeature.fiscal_year == year)
            .order_by(Company.ticker)
        )
        financials = [_Financials.from_row(candidate, raw, exchange) for candidate, raw, exchange in rows]
        subject = next((item for item in financials if item.company.id == company.id), None)
        if subject is None:
            return None

        size_percentile = None
        group = None
        peers = []
        other_companies = [item for item in financials if item.company.id != company.id]
        if subject.assets is not None:
            assets = sorted(item.assets for item in financials if item.assets is not None)
            size_percentile = _percentile_in(subject.assets, assets)
            group = _size_group(size_percentile)
            peers = [
                item for item in other_companies
                if item.assets is not None
                and _size_group(_percentile_in(item.assets, assets)) == group
            ]

        industry = subject.industry.casefold() if subject.industry is not None else None
        industry_peers = [
            item for item in other_companies
            if industry is not None and item.industry is not None and item.industry.casefold() == industry
        ]

        if score is None:
            score = self._score(company, year)
        score_comparison = None
        if score is not None:
            exchange_scores = {}
            if peers or industry_peers:
                exchange_scores = dict(self.session.execute(
                    select(Score.company_id, Score.score)
                    .join(Company, Company.id == Score.company_id)
                    .join(FinancialFeature, and_(
                        FinancialFeature.company_id == Score.company_id, FinancialFeature.fiscal_year == year,
                    ))
                    .where(market == subject.exchange, Score.fiscal_year == year,
                           Score.model_version == score.model_version)
                ).all())
            score_comparison = PeerScore(
                **_peer_metric(
                    score.score,
                    [exchange_scores[item.company.id] for item in peers if item.company.id in exchange_scores],
                    [exchange_scores[item.company.id] for item in industry_peers if item.company.id in exchange_scores],
                ).model_dump(),
                model_version=score.model_version,
            )
        return PeerComparison(
            ticker=company.ticker, exchange=subject.exchange, fiscal_year=year, industry=subject.industry,
            total_assets=subject.assets, size_group=group, size_percentile=size_percentile,
            peers=[
                PeerCompany(ticker=item.company.ticker, name=item.company.name, exchange=item.exchange,
                            total_assets=item.assets)
                for item in peers
            ],
            peer_count=len(peers), score=score_comparison,
            metrics={
                metric: _peer_metric(
                    value,
                    [item.values[metric] for item in peers if metric in item.values],
                    [item.values[metric] for item in industry_peers if metric in item.values],
                )
                for metric, value in subject.values.items()
            },
        )
