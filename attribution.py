"""Decomposes realized P&L across the dimensions available on Project #31's
`trades` table -- direction, scanner score, conviction quality (cq), ticker,
and day of week -- so it's possible to answer "which kind of trade is
actually making the money" instead of only "how much did we make."

The `trades` table doesn't persist which individual signals fired on a given
trade -- Project #45 (signal-explainer) reads that live from the scanner's
dashboard API, not from Postgres, precisely because it isn't stored
historically. So per-signal attribution (validating CATEGORY_WEIGHTS from
Project #17/#45) isn't in scope here; these five are the dimensions that
genuinely exist on every closed trade.
"""
from __future__ import annotations

import pandas as pd

SCORE_BUCKETS = [
    ("< 60", None, 60),
    ("60-69", 60, 70),
    ("70-79", 70, 80),
    ("80-89", 80, 90),
    ("90-100", 90, 101),
]

DAYS_OF_WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def compute_r_multiple(row: pd.Series) -> float | None:
    """pnl_usd expressed as a multiple of the dollar risk the trade was
    entered with (entry vs. intended stop, times size). None if the risk
    can't be determined -- same formula as Project #35's report_data.py.
    """
    entry, stop, qty, pnl = row["entry_fill_price"], row["intended_stop"], row["qty"], row["pnl_usd"]
    if pd.isna(entry) or pd.isna(stop) or pd.isna(qty) or pd.isna(pnl):
        return None

    risk_per_share = abs(entry - stop)
    if risk_per_share <= 0:
        return None

    total_risk = risk_per_share * qty
    if total_risk <= 0:
        return None

    return pnl / total_risk


def _score_bucket(score) -> str:
    if pd.isna(score):
        return "Unrated"
    for label, lo, hi in SCORE_BUCKETS:
        if (lo is None or score >= lo) and score < hi:
            return label
    return SCORE_BUCKETS[-1][0]  # scores >= the top bucket's upper bound


def prepare_trades(trades: list[dict]) -> pd.DataFrame:
    """Adds the derived columns attribution groups on: r_multiple,
    score_bucket, cq_group (cq with nulls labeled), and day_of_week (from
    exit_filled_at, in ET -- same boundary convention as db.py)."""
    df = pd.DataFrame(trades)
    if df.empty:
        return df

    df["r_multiple"] = df.apply(compute_r_multiple, axis=1)
    df["score_bucket"] = df["score"].apply(_score_bucket)
    df["cq_group"] = df["cq"].fillna("Unrated")
    df["day_of_week"] = (
        pd.to_datetime(df["exit_filled_at"], utc=True).dt.tz_convert("America/New_York").dt.day_name()
    )
    return df


def summarize(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"trade_count": 0, "total_pnl": 0.0, "win_rate": None, "avg_r": None}

    total_pnl = float(df["pnl_usd"].sum())
    win_rate = float((df["outcome"] == "WIN").mean() * 100)
    valid_r = df["r_multiple"].dropna()
    avg_r = float(valid_r.mean()) if not valid_r.empty else None

    return {"trade_count": len(df), "total_pnl": total_pnl, "win_rate": win_rate, "avg_r": avg_r}


def attribute_by(df: pd.DataFrame, column: str, labels: list[str] | None = None) -> pd.DataFrame:
    """Per-group trade_count, total_pnl, pct_of_total_pnl, win_rate, and
    avg_r for `column`. `labels`, if given, forces every named group to
    appear even with zero trades -- same "always show the full set"
    convention as Project #35's R-multiple buckets.
    """
    if df.empty:
        return pd.DataFrame(
            {"trade_count": pd.Series(dtype=int), "total_pnl": pd.Series(dtype=float),
             "pct_of_total_pnl": pd.Series(dtype=float), "win_rate": pd.Series(dtype=float),
             "avg_r": pd.Series(dtype=float)},
            index=pd.Index(labels or [], name=column),
        )

    grand_total = df["pnl_usd"].sum()

    def _agg(group: pd.DataFrame) -> pd.Series:
        total_pnl = group["pnl_usd"].sum()
        valid_r = group["r_multiple"].dropna()
        return pd.Series({
            "trade_count": len(group),
            "total_pnl": float(total_pnl),
            "pct_of_total_pnl": float(total_pnl / grand_total * 100) if grand_total != 0 else None,
            "win_rate": float((group["outcome"] == "WIN").mean() * 100),
            "avg_r": float(valid_r.mean()) if not valid_r.empty else None,
        })

    result = df.groupby(column).apply(_agg, include_groups=False)

    if labels:
        result = result.reindex(labels)
        result["trade_count"] = result["trade_count"].fillna(0).astype(int)
        result["total_pnl"] = result["total_pnl"].fillna(0.0)

    result.index.name = column
    return result


def build_attribution_report(trades: list[dict]) -> dict:
    df = prepare_trades(trades)
    return {
        "summary": summarize(df),
        "by_direction": attribute_by(df, "direction"),
        "by_score_bucket": attribute_by(df, "score_bucket", labels=[b[0] for b in SCORE_BUCKETS]),
        "by_cq": attribute_by(df, "cq_group"),
        "by_ticker": attribute_by(df, "ticker"),
        "by_day_of_week": attribute_by(df, "day_of_week", labels=DAYS_OF_WEEK),
    }
