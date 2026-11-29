import logging
from collections.abc import Callable, Iterable
from typing import TypeVar

from pydantic import BaseModel, ValidationError
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import Float, and_, case, func, literal_column, select, try_cast
from sqlalchemy.orm import Session

from app.modules.companies.models import Company, FinancialFeature, fiscal_exchange
from app.modules.portfolio.schemas import (
    Direction, Distribution, GroupBy, Heatmap, Mover, Movers, RiskCount, RiskDelta,
    RiskGroup, Snapshot, Summary, SummaryDelta, Trend, TrendPoint,
)
from app.modules.scores.models import Score


logger = logging.getLogger(__name__)
CACHE_TTL = 300
CACHE_PREFIX = "portfolio:v1"
CACHE_GENERATION_KEY = f"{CACHE_PREFIX}:generation"
RISK_LEVELS = ("low", "medium", "high")
Result = TypeVar("Result", bound=BaseModel)


def annual_scores(first_year: int, last_year: int):
    ranked = (
        select(
            Score.company_id, Score.fiscal_year, Score.score, Score.threshold, Score.model_version,
            func.row_number().over(
                partition_by=(Score.fiscal_year, Score.company_id),
                order_by=(Score.scored_at.desc(), Score.id.desc()),
            ).label("ordinal"),
        )
        .where(Score.fiscal_year.between(first_year, last_year))
        .subquery()
    )
    return (
        select(
            ranked.c.company_id, ranked.c.fiscal_year, ranked.c.score, ranked.c.model_version,
            case(
                (ranked.c.score >= ranked.c.threshold, "high"),
                (ranked.c.score >= ranked.c.threshold * 0.5, "medium"),
                else_="low",
            ).label("risk_level"),
        )
        .where(ranked.c.ordinal == 1)
        .cte()
    )


def _risk_breakdown(counts: dict[str, int]) -> tuple[int, dict[str, RiskCount]]:
    total = sum(counts.values())
    return total, {
        level: RiskCount(count=counts.get(level, 0), percent=100 * counts.get(level, 0) / total if total else 0)
        for level in RISK_LEVELS
    }


def _counts_by_group(rows: Iterable) -> dict:
    counts = {}
    for group, level, count in rows:
        counts.setdefault(group, {})[level] = count
    return counts


def _size_groups(year: int):
    assets = try_cast(func.json_value(FinancialFeature.feature_data, literal_column("'$.total_assets'")), Float)
    population = (
        select(FinancialFeature.company_id, Company.exchange, assets.label("assets"))
        .join(Company, Company.id == FinancialFeature.company_id)
        .where(FinancialFeature.fiscal_year == year, assets > 0)
        .subquery()
    )
    # Match the Companies peer percentile, including the midrank for ties.
    lower = func.rank().over(partition_by=population.c.exchange, order_by=population.c.assets) - 1
    tied = func.count().over(partition_by=(population.c.exchange, population.c.assets))
    size = func.count().over(partition_by=population.c.exchange)
    midpoint_times_six = 6 * lower + 3 * (tied - 1)
    return select(
        population.c.company_id,
        case(
            (size == 1, "medium"),
            (midpoint_times_six < 2 * (size - 1), "small"),
            (midpoint_times_six < 4 * (size - 1), "medium"),
            else_="large",
        ).label("size_bucket"),
    ).subquery()


class PortfolioService:
    def __init__(self, session: Session, redis: Redis) -> None:
        self.session = session
        self.redis = redis

    def _cached(self, key: str, schema: type[Result], query: Callable[[], Result]) -> Result:
        try:
            generation = self.redis.get(CACHE_GENERATION_KEY) or "initial"
            key = f"{CACHE_PREFIX}:{generation}:{key}"
            if (raw := self.redis.get(key)) is not None:
                return schema.model_validate_json(raw)
        except RedisError:
            logger.warning("portfolio_cache_read_failed")
            return query()
        except ValidationError:
            logger.warning("portfolio_cache_payload_invalid")

        result = query()
        try:
            self.redis.setex(key, CACHE_TTL, result.model_dump_json())
        except RedisError:
            logger.warning("portfolio_cache_write_failed")
        return result

    def _year(self, year: int | None) -> int | None:
        return year if year is not None else self.session.scalar(select(func.max(Score.fiscal_year)))

    def summary(self, year: int | None) -> Summary:
        return self._cached(f"summary:{year}", Summary, lambda: self._summary(self._year(year)))

    def _summary(self, year: int | None) -> Summary:
        if year is None:
            total, levels = _risk_breakdown({})
            return Summary(year=None, total_companies=total, risk_levels=levels, previous_year=None, delta=None)

        scores = annual_scores(max(1, year - 1), year)
        counts = _counts_by_group(self.session.execute(
            select(scores.c.fiscal_year, scores.c.risk_level, func.count())
            .group_by(scores.c.fiscal_year, scores.c.risk_level)
        ))
        total, levels = _risk_breakdown(counts.get(year, {}))
        prior_total, prior_levels = _risk_breakdown(counts.get(year - 1, {}))
        previous = Snapshot(year=year - 1, total_companies=prior_total, risk_levels=prior_levels) if year > 1 else None
        delta = None
        if total and prior_total:
            delta = SummaryDelta(total_companies=total - prior_total, risk_levels={
                level: RiskDelta(
                    count=levels[level].count - prior_levels[level].count,
                    percentage_points=levels[level].percent - prior_levels[level].percent,
                ) for level in RISK_LEVELS
            })
        return Summary(year=year, total_companies=total, risk_levels=levels, previous_year=previous, delta=delta)

    def _groups(self, year: int | None, group_by: str) -> list[RiskGroup]:
        if year is None:
            return []
        scores = annual_scores(year, year)
        source = scores
        if group_by == "exchange":
            group = fiscal_exchange()
            source = source.join(Company, Company.id == scores.c.company_id).outerjoin(FinancialFeature, and_(
                FinancialFeature.company_id == scores.c.company_id, FinancialFeature.fiscal_year == year,
            ))
        elif group_by == "industry":
            industry = func.json_value(FinancialFeature.feature_data, literal_column("'$.industry'"))
            industries = (
                select(FinancialFeature.company_id, func.nullif(func.trim(industry), "").label("industry"))
                .where(FinancialFeature.fiscal_year == year)
                .subquery()
            )
            group = industries.c.industry
            source = source.outerjoin(industries, industries.c.company_id == scores.c.company_id)
        else:
            sizes = _size_groups(year)
            group = sizes.c.size_bucket
            source = source.outerjoin(sizes, sizes.c.company_id == scores.c.company_id)

        counts = _counts_by_group(self.session.execute(
            select(group, scores.c.risk_level, func.count()).select_from(source).group_by(group, scores.c.risk_level)
            .order_by(group)
        ))
        groups = []
        for name, levels in counts.items():
            total, risks = _risk_breakdown(levels)
            groups.append(RiskGroup(group=name, total_companies=total, risk_levels=risks))
        return groups

    def distribution(self, year: int | None, group_by: GroupBy) -> Distribution:
        def query() -> Distribution:
            resolved_year = self._year(year)
            return Distribution(year=resolved_year, group_by=group_by, groups=self._groups(resolved_year, group_by))

        return self._cached(f"distribution-v2:{year}:{group_by}", Distribution, query)

    def heatmap(self, year: int | None) -> Heatmap:
        def query() -> Heatmap:
            resolved_year = self._year(year)
            groups = self._groups(resolved_year, "industry")
            if any(group.group is not None for group in groups):
                return Heatmap(year=resolved_year, group_by="industry", fallback_reason=None, groups=groups)
            return Heatmap(
                year=resolved_year, group_by="size_bucket", fallback_reason="no_industry_data",
                groups=self._groups(resolved_year, "size_bucket"),
            )

        return self._cached(f"heatmap:{year}", Heatmap, query)

    def movers(self, year: int | None, direction: Direction, limit: int, *, same_basis: bool = False) -> Movers:
        return self._cached(
            f"movers-v2:{year}:{direction}:{limit}:{same_basis}", Movers,
            lambda: self._movers(self._year(year), direction, limit, same_basis=same_basis),
        )

    def _movers(self, year: int | None, direction: Direction, limit: int, *, same_basis: bool) -> Movers:
        if year is None or year == 1:
            return Movers(year=year, previous_year=None, direction=direction, items=[])

        scores = annual_scores(year - 1, year)
        prior = scores.alias("prior")
        delta = scores.c.score - prior.c.score
        query = (
            select(
                Company.ticker, Company.name, fiscal_exchange().label("exchange"), scores.c.score,
                prior.c.score.label("previous_score"), delta.label("delta"),
                scores.c.model_version, prior.c.model_version.label("previous_model_version"), scores.c.risk_level,
            )
            .select_from(scores)
            .join(prior, and_(prior.c.company_id == scores.c.company_id, prior.c.fiscal_year == year - 1))
            .join(Company, Company.id == scores.c.company_id)
            .outerjoin(FinancialFeature, and_(
                FinancialFeature.company_id == scores.c.company_id, FinancialFeature.fiscal_year == year,
            ))
            .where(scores.c.fiscal_year == year)
        )
        if same_basis:
            comparable = query.where(scores.c.model_version == prior.c.model_version).cte()
            population = comparable.alias()
            basis = (
                select(population.c.model_version)
                .group_by(population.c.model_version)
                .order_by(func.count().desc(), population.c.model_version)
                .limit(1)
                .scalar_subquery()
            )
            movers = select(comparable).where(comparable.c.model_version == basis).subquery()
        else:
            movers = query.subquery()
        difference = movers.c.delta
        change = difference > 0 if direction == "worse" else difference < 0
        order = difference.desc() if direction == "worse" else difference.asc()
        rows = self.session.execute(select(movers).where(change).order_by(order, movers.c.ticker).limit(limit)).mappings()
        return Movers(year=year, previous_year=year - 1, direction=direction, items=[Mover(**row) for row in rows])

    def trend(self, years: int) -> Trend:
        def query() -> Trend:
            latest = self._year(None)
            if latest is None:
                return Trend(items=[])
            first_year = max(1, latest - years + 1)
            scores = annual_scores(first_year, latest)
            counts = _counts_by_group(self.session.execute(
                select(scores.c.fiscal_year, scores.c.risk_level, func.count())
                .group_by(scores.c.fiscal_year, scores.c.risk_level)
            ))
            items = []
            for year in range(first_year, latest + 1):
                levels = counts.get(year, {})
                items.append(TrendPoint(
                    year=year, high_risk_count=levels.get("high", 0), total_companies=sum(levels.values()),
                ))
            return Trend(items=items)

        return self._cached(f"trend:{years}", Trend, query)
