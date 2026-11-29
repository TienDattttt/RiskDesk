import csv
from importlib.resources import files


def load_company_names() -> dict[str, str]:
    snapshot = files("app.db").joinpath("company_names_20261129.csv")
    with snapshot.open(encoding="utf-8", newline="") as stream:
        return {row["ticker"]: row["name"] for row in csv.DictReader(stream)}
