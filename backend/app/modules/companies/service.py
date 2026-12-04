import json
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import isfinite
from statistics import mean, median

from fastapi import HTTPException
from sqlalchemy import and_, case, false, func, literal_column, or_, select
from sqlalchemy.orm import Session, aliased

from app.modules.companies.models import Company, FinancialFeature, fiscal_exchange
from app.modules.inference.loader import LoadedModel
from app.modules.inference.service import ScoringService
from app.modules.model_versions.registry import VN_DISTRESS, get_production_version
from app.modules.companies.schemas import (
    AnnualScore,
    CompanyDirectoryItem,
    CompanyList,
    CompanyProfile,
    CompanySummary,
    Contribution,
    DirectoryRiskFilter,
    DirectorySortBy,
    FinancialPoint,
    FinancialTrend,
    PeerCompany,
    PeerComparison,
    PeerMetric,
    PeerScore,
    RiskLevel,
    ScoreBreakdown,
    ScoreHistory,
    ScorePoint,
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
        and not (feature.startswith("missingindicator_") and value == 0)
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
    entity_type: str | None
    values: dict[str, float]

    @classmethod
    def from_row(cls, company: Company, raw: str, exchange: str) -> "_Financials":
        data = _features(raw)
        industry = data.get("industry")
        reported = data.get("reported_financials")
        raw_entity = reported.get("entity_type") if isinstance(reported, dict) else None
        entity_type = raw_entity.strip() or None if isinstance(raw_entity, str) else None
        values = _financial_values(data)
        assets = values.get("total_assets")
        return cls(
            company=company, exchange=exchange, assets=assets if assets is not None and assets > 0 else None,
            industry=(industry.strip() or None) if isinstance(industry, str) else None,
            entity_type=entity_type, values=values,
        )


def _peer_metric(value: float, peer_values: list[float], industry_values: list[float]) -> PeerMetric:
    return PeerMetric(
        value=value,
        peer_average=mean(peer_values) if peer_values else None,
        industry_average=mean(industry_values) if industry_values else None,
        percentile=_percentile_in(value, sorted([value, *peer_values])) if peer_values else None,
        peer_count=len(peer_values),
        peer_median=median(peer_values) if peer_values else None,
        industry_median=median(industry_values) if industry_values else None,
    )


class CompanyService:
    def __init__(self, session: Session, *, model_version: str | None = None) -> None:
        self.session = session
        if model_version is None:
            active = get_production_version(session, family=VN_DISTRESS)
            model_version = active.version if active is not None else None
        self.model_version = model_version

    def list_companies(
        self,
        page: int,
        page_size: int,
        exchange: str | None,
        search: str | None,
        *,
        risk_level: DirectoryRiskFilter | None = None,
        sort_by: DirectorySortBy = "ticker",
    ) -> CompanyList:
        version_filter = (
            and_(Score.model_version == self.model_version, Score.run_purpose == "production")
            if self.model_version is not None
            else false()
        )
        ranked_scores = (
            select(
                Score.company_id.label("company_id"),
                Score.fiscal_year.label("fiscal_year"),
                Score.score.label("score"),
                case(
                    (Score.score >= Score.threshold, "high"),
                    (Score.score >= Score.threshold * 0.5, "medium"),
                    else_="low",
                ).label("risk_level"),
                func.row_number()
                .over(
                    partition_by=Score.company_id,
                    order_by=(Score.fiscal_year.desc(), Score.scored_at.desc(), Score.id.desc()),
                )
                .label("year_rank"),
            )
            .where(version_filter)
            .cte("ranked_scores")
        )
        score_summary = (
            select(
                ranked_scores.c.company_id.label("company_id"),
                func.max(case((ranked_scores.c.year_rank == 1, ranked_scores.c.fiscal_year))).label("latest_year"),
                func.max(case((ranked_scores.c.year_rank == 1, ranked_scores.c.score))).label("latest_score"),
                func.max(case((ranked_scores.c.year_rank == 1, ranked_scores.c.risk_level))).label("risk_level"),
                func.max(case((ranked_scores.c.year_rank == 2, ranked_scores.c.fiscal_year))).label("y2"),
                func.max(case((ranked_scores.c.year_rank == 2, ranked_scores.c.score))).label("s2"),
                func.max(case((ranked_scores.c.year_rank == 3, ranked_scores.c.fiscal_year))).label("y3"),
                func.max(case((ranked_scores.c.year_rank == 3, ranked_scores.c.score))).label("s3"),
                func.max(case((ranked_scores.c.year_rank == 4, ranked_scores.c.fiscal_year))).label("y4"),
                func.max(case((ranked_scores.c.year_rank == 4, ranked_scores.c.score))).label("s4"),
                func.max(case((ranked_scores.c.year_rank == 5, ranked_scores.c.fiscal_year))).label("y5"),
                func.max(case((ranked_scores.c.year_rank == 5, ranked_scores.c.score))).label("s5"),
            )
            .where(ranked_scores.c.year_rank <= 5)
            .group_by(ranked_scores.c.company_id)
            .cte("score_summary")
        )
        ranked_ff = (
            select(
                FinancialFeature.company_id.label("company_id"),
                func.nullif(
                    func.trim(
                        func.json_value(
                            FinancialFeature.feature_data,
                            literal_column("'$.reported_financials.entity_type'"),
                        )
                    ),
                    "",
                ).label("entity_type"),
                func.row_number()
                .over(
                    partition_by=FinancialFeature.company_id,
                    order_by=FinancialFeature.fiscal_year.desc(),
                )
                .label("ff_rank"),
            )
            .cte("ranked_ff")
        )
        latest_ff = (
            select(ranked_ff.c.company_id, ranked_ff.c.entity_type)
            .where(ranked_ff.c.ff_rank == 1)
            .cte("latest_ff")
        )

        scored_ff = aliased(FinancialFeature)
        directory_exchange = fiscal_exchange(Company.exchange, scored_ff.feature_data)

        filters = []
        if exchange:
            filters.append(directory_exchange == exchange.strip().upper())
        if search and (term := search.strip()):
            literal = term.replace("!", "!!").replace("%", "!%").replace("_", "!_").replace("[", "![")
            pattern = f"%{literal}%"
            filters.append(or_(Company.ticker.ilike(pattern, escape="!"), Company.name.ilike(pattern, escape="!")))
        if risk_level == "unscored":
            filters.append(score_summary.c.latest_score.is_(None))
        elif risk_level is not None:
            filters.append(score_summary.c.risk_level == risk_level)

        previous_score_expr = case(
            (score_summary.c.y2 == score_summary.c.latest_year - 1, score_summary.c.s2),
        )
        score_delta_expr = case(
            (
                score_summary.c.y2 == score_summary.c.latest_year - 1,
                score_summary.c.latest_score - score_summary.c.s2,
            ),
        )
        if sort_by == "score_desc":
            ordering = (
                case((score_summary.c.latest_score.is_(None), 1), else_=0),
                score_summary.c.latest_score.desc(),
                Company.ticker.asc(),
            )
        elif sort_by == "score_asc":
            ordering = (
                case((score_summary.c.latest_score.is_(None), 1), else_=0),
                score_summary.c.latest_score.asc(),
                Company.ticker.asc(),
            )
        elif sort_by == "delta_desc":
            ordering = (
                case((score_delta_expr.is_(None), 1), else_=0),
                score_delta_expr.desc(),
                Company.ticker.asc(),
            )
        else:
            ordering = (Company.ticker.asc(),)

        query = (
            select(
                Company.ticker,
                Company.name,
                directory_exchange.label("exchange"),
                score_summary.c.latest_year,
                score_summary.c.latest_score,
                previous_score_expr.label("previous_score"),
                score_delta_expr.label("score_delta"),
                score_summary.c.risk_level,
                latest_ff.c.entity_type,
                score_summary.c.y2,
                score_summary.c.s2,
                score_summary.c.y3,
                score_summary.c.s3,
                score_summary.c.y4,
                score_summary.c.s4,
                score_summary.c.y5,
                score_summary.c.s5,
                func.count().over().label("total_count"),
            )
            .select_from(Company)
            .outerjoin(score_summary, score_summary.c.company_id == Company.id)
            .outerjoin(
                scored_ff,
                and_(scored_ff.company_id == Company.id, scored_ff.fiscal_year == score_summary.c.latest_year),
            )
            .outerjoin(latest_ff, latest_ff.c.company_id == Company.id)
            .where(*filters)
            .order_by(*ordering)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = self.session.execute(query).mappings().all()
        if rows:
            total = rows[0]["total_count"]
        elif page == 1:
            total = 0
        else:
            count_query = (
                select(func.count())
                .select_from(Company)
                .outerjoin(score_summary, score_summary.c.company_id == Company.id)
                .outerjoin(
                    scored_ff,
                    and_(scored_ff.company_id == Company.id, scored_ff.fiscal_year == score_summary.c.latest_year),
                )
                .where(*filters)
            )
            total = self.session.execute(count_query).scalar_one()

        items = []
        for row in rows:
            recent = [
                ScorePoint(year=yr, score=sc)
                for yr, sc in (
                    (row["y5"], row["s5"]),
                    (row["y4"], row["s4"]),
                    (row["y3"], row["s3"]),
                    (row["y2"], row["s2"]),
                    (row["latest_year"], row["latest_score"]),
                )
                if yr is not None and sc is not None
            ]
            items.append(
                CompanyDirectoryItem(
                    ticker=row["ticker"],
                    name=row["name"],
                    exchange=row["exchange"],
                    latest_year=row["latest_year"],
                    latest_score=row["latest_score"],
                    previous_score=row["previous_score"],
                    score_delta=row["score_delta"],
                    risk_level=row["risk_level"],
                    entity_type=row["entity_type"],
                    recent_scores=recent,
                )
            )
        return CompanyList(items=items, page=page, page_size=page_size, total=total)

    def _company(self, ticker: str) -> Company:
        ticker = ticker.strip().upper()
        if not ticker or len(ticker) > 20:
            raise HTTPException(status_code=404, detail=f"Company {ticker} not found")
        company = self.session.scalar(select(Company).where(Company.ticker == ticker))
        if company is None:
            raise HTTPException(status_code=404, detail=f"Company {ticker} not found")
        return company

    def _score(self, company: Company, year: int | None = None) -> Score | None:
        if self.model_version is None:
            return None
        query = select(Score).where(
            Score.company_id == company.id,
            Score.model_version == self.model_version,
            Score.run_purpose == "production",
        )
        if year is not None:
            query = query.where(Score.fiscal_year == year)
        return self.session.scalar(
            query.order_by(Score.fiscal_year.desc(), Score.scored_at.desc(), Score.id.desc()).limit(1)
        )

    def profile(self, ticker: str, year: int | None = None) -> CompanyProfile:
        company = self._company(ticker)
        summary = CompanySummary.model_validate(company).model_dump()
        score = self._score(company, year)
        if score is None:
            return CompanyProfile(**summary)
        lower, equal, population = self.session.execute(
            select(
                func.count(case((Score.score < score.score, 1))),
                func.count(case((Score.score == score.score, 1))),
                func.count(),
            ).where(
                Score.fiscal_year == score.fiscal_year,
                Score.model_version == score.model_version,
                Score.run_purpose == "production",
            )
        ).one()
        return CompanyProfile(
            **summary, **_annual_score(score).model_dump(), percentile=percentile(lower, equal, population),
        )

    def score_history(self, ticker: str, years: int) -> ScoreHistory:
        return self._score_history(self._company(ticker), years)

    def _score_history(self, company: Company, years: int, latest: Score | None = None) -> ScoreHistory:
        if self.model_version is None:
            return ScoreHistory(ticker=company.ticker, items=[])
        scope = [
            Score.company_id == company.id,
            Score.model_version == self.model_version,
            Score.run_purpose == "production",
        ]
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

    def score_breakdown(self, ticker: str, year: int | None, *, model: LoadedModel | None = None) -> ScoreBreakdown:
        company = self._company(ticker)
        breakdown, _ = self.resolve_breakdown(company, self._require_score(company, year), model=model)
        return breakdown

    def resolve_breakdown(
        self, company: Company, score: Score, *, model: LoadedModel | None = None,
    ) -> tuple[ScoreBreakdown, str]:
        breakdown = self._breakdown(score, company.ticker)
        if breakdown.contributions:
            return breakdown, "stored"
        if model is not None and model.model_version == score.model_version:
            inputs = self.model_inputs(company.id, score.fiscal_year)
            points = ScoringService(model).reproduce_contributions(score.score, inputs)
            if points:
                breakdown.contributions = sorted(
                    (Contribution(feature=point.feature, contribution=point.contribution) for point in points),
                    key=lambda point: (-abs(point.contribution), point.feature),
                )
                return breakdown, "reproduced"
        return breakdown, "unavailable"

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
        self, ticker: str, years: int, year: int | None = None, *, model: LoadedModel | None = None,
    ) -> tuple[Company, ScoreBreakdown, ScoreHistory, PeerComparison | None, str, bool | None]:
        company = self._company(ticker)
        score = self._require_score(company, year)
        breakdown, source = self.resolve_breakdown(company, score, model=model)
        return (
            company, breakdown, self._score_history(company, years, score),
            self._peers(company, score.fiscal_year, score=score),
            source, score.current_interest_shortfall,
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
        eligible_subject = subject.entity_type in (None, "non_financial")
        eligible_population = [
            item for item in financials if item.entity_type in (None, "non_financial")
        ] if eligible_subject else []
        other_companies = [item for item in eligible_population if item.company.id != company.id]
        if eligible_subject and subject.assets is not None:
            assets = sorted(item.assets for item in eligible_population if item.assets is not None)
            size_percentile = _percentile_in(subject.assets, assets)
            group = _size_group(size_percentile)
            peers = [
                item for item in other_companies
                if item.assets is not None
                and _size_group(_percentile_in(item.assets, assets)) == group
            ]

        industry = subject.industry.casefold() if eligible_subject and subject.industry is not None else None
        industry_peers = [
            item for item in other_companies
            if industry is not None and item.industry is not None and item.industry.casefold() == industry
        ]

        if score is None:
            score = self._score(company, year)
        score_model_version = score.model_version if score is not None else self.model_version
        exchange_scores: dict[int, tuple[float, RiskLevel]] = {}
        if score_model_version is not None and (peers or industry_peers):
            score_rows = self.session.execute(
                select(Score.company_id, Score.score, Score.threshold)
                .join(Company, Company.id == Score.company_id)
                .join(FinancialFeature, and_(
                    FinancialFeature.company_id == Score.company_id, FinancialFeature.fiscal_year == year,
                ))
                .where(
                    market == subject.exchange,
                    Score.fiscal_year == year,
                    Score.model_version == score_model_version,
                    Score.run_purpose == "production",
                )
            ).all()
            exchange_scores = {
                company_id: (score_value, risk_level(score_value, threshold))
                for company_id, score_value, threshold in score_rows
            }
        score_comparison = None
        if score is not None:
            score_comparison = PeerScore(
                **_peer_metric(
                    score.score,
                    [exchange_scores[item.company.id][0] for item in peers if item.company.id in exchange_scores],
                    [exchange_scores[item.company.id][0] for item in industry_peers if item.company.id in exchange_scores],
                ).model_dump(),
                model_version=score.model_version,
            )
        return PeerComparison(
            ticker=company.ticker, exchange=subject.exchange, fiscal_year=year, industry=subject.industry,
            total_assets=subject.assets, size_group=group, size_percentile=size_percentile,
            peers=[
                PeerCompany(
                    ticker=item.company.ticker,
                    name=item.company.name,
                    exchange=item.exchange,
                    total_assets=item.assets,
                    score=exchange_scores[item.company.id][0] if item.company.id in exchange_scores else None,
                    risk_level=exchange_scores[item.company.id][1] if item.company.id in exchange_scores else None,
                )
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
