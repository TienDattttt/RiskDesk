from __future__ import annotations

import pandas as pd


def add_v3_labels(features_df: pd.DataFrame) -> pd.DataFrame:
    """Attach forward consecutive-year targets separated into onset (bad_t=0) and continuation (bad_t=1)."""
    df = features_df.copy().sort_values(["ticker", "year"]).reset_index(drop=True)
    df["target_year"] = df["year"] + 1
    nxt = df[["ticker", "year", "current_bad_vas"]].rename(
        columns={"year": "target_year", "current_bad_vas": "next_bad_vas"},
    )
    df = df.merge(nxt, on=["ticker", "target_year"], how="left")

    df["y_onset"] = pd.Series(pd.NA, index=df.index, dtype="Int64")
    df["y_continuation"] = pd.Series(pd.NA, index=df.index, dtype="Int64")
    df["y_two_year"] = pd.Series(pd.NA, index=df.index, dtype="Int64")

    valid_pair = df["current_bad_vas"].notna() & df["next_bad_vas"].notna()
    onset_mask = valid_pair & (df["current_bad_vas"] == 0)
    cont_mask = valid_pair & (df["current_bad_vas"] == 1)

    df.loc[onset_mask, "y_onset"] = df.loc[onset_mask, "next_bad_vas"].astype("Int64")
    df.loc[cont_mask, "y_continuation"] = df.loc[cont_mask, "next_bad_vas"].astype("Int64")
    df.loc[valid_pair, "y_two_year"] = (
        (df.loc[valid_pair, "current_bad_vas"] == 1) & (df.loc[valid_pair, "next_bad_vas"] == 1)
    ).astype("Int64")
    return df


def split_distress_v3(labeled_df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Strict non-overlapping temporal split with 1-year outcome embargoes (2021, 2023)."""
    return {
        "train": labeled_df.loc[labeled_df["target_year"] <= 2020].copy(),
        "validation": labeled_df.loc[labeled_df["target_year"] == 2022].copy(),
        "test": labeled_df.loc[labeled_df["target_year"].isin([2024, 2025])].copy(),
    }
