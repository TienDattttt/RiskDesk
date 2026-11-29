from datetime import date, datetime, time
from typing import Annotated, Self

from pydantic import BaseModel, BeforeValidator, model_validator

from app.modules.watchlist.schemas import as_utc


def parse_date_bound(value: object) -> date | datetime:
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError("Use an ISO date or datetime")
    if len(value) == 10:
        return date.fromisoformat(value)
    return datetime.fromisoformat(value)


DateBound = Annotated[date | datetime, BeforeValidator(parse_date_bound)]


class DateRange(BaseModel):
    date_from: DateBound | None = None
    date_to: DateBound | None = None

    @staticmethod
    def utc_bound(value: date | datetime) -> datetime:
        if isinstance(value, datetime):
            return as_utc(value).replace(tzinfo=None)
        return datetime.combine(value, time.min)

    @model_validator(mode="after")
    def validate_date_range(self) -> Self:
        try:
            start = self.utc_bound(self.date_from) if self.date_from is not None else None
            end = self.utc_bound(self.date_to) if self.date_to is not None else None
        except OverflowError as exc:
            raise ValueError("Date is out of range in UTC") from exc
        if start is not None and end is not None:
            reversed_range = start > end if isinstance(self.date_to, datetime) else start.date() > end.date()
            if reversed_range:
                raise ValueError("date_from must be at or before date_to")
        return self
