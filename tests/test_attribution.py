import pandas as pd
import pytest

import attribution


def _trade(**overrides):
    trade = {
        "ticker": "SPY", "direction": "BULL", "score": 75, "cq": "A",
        "qty": 10.0, "entry_fill_price": 100.0, "intended_stop": 99.0,
        "exit_fill_price": 101.0, "pnl_usd": 10.0, "outcome": "WIN",
        "exit_filled_at": "2026-07-13T15:30:00+00:00",  # Monday, ET
    }
    trade.update(overrides)
    return trade


def test_compute_r_multiple():
    row = pd.Series(_trade(entry_fill_price=100.0, intended_stop=99.0, qty=10.0, pnl_usd=20.0))
    assert attribution.compute_r_multiple(row) == pytest.approx(2.0)


def test_compute_r_multiple_none_when_stop_missing():
    row = pd.Series(_trade(intended_stop=None))
    assert attribution.compute_r_multiple(row) is None


def test_compute_r_multiple_none_when_zero_risk():
    row = pd.Series(_trade(entry_fill_price=100.0, intended_stop=100.0))
    assert attribution.compute_r_multiple(row) is None


@pytest.mark.parametrize("score,expected", [
    (0, "< 60"), (59, "< 60"), (60, "60-69"), (69, "60-69"),
    (70, "70-79"), (89, "80-89"), (90, "90-100"), (100, "90-100"), (150, "90-100"),
])
def test_score_bucket_boundaries(score, expected):
    assert attribution._score_bucket(score) == expected


def test_score_bucket_none_is_unrated():
    assert attribution._score_bucket(None) == "Unrated"


def test_prepare_trades_empty_returns_empty_dataframe():
    df = attribution.prepare_trades([])
    assert df.empty


def test_prepare_trades_adds_derived_columns():
    df = attribution.prepare_trades([_trade()])
    assert df.loc[0, "r_multiple"] == pytest.approx(1.0)
    assert df.loc[0, "score_bucket"] == "70-79"
    assert df.loc[0, "cq_group"] == "A"
    assert df.loc[0, "day_of_week"] == "Monday"


def test_prepare_trades_cq_none_becomes_unrated():
    df = attribution.prepare_trades([_trade(cq=None)])
    assert df.loc[0, "cq_group"] == "Unrated"


def test_summarize_empty():
    assert attribution.summarize(pd.DataFrame()) == {
        "trade_count": 0, "total_pnl": 0.0, "win_rate": None, "avg_r": None,
    }


def test_summarize_aggregates_across_trades():
    df = attribution.prepare_trades([
        _trade(pnl_usd=10.0, outcome="WIN"),
        _trade(pnl_usd=-5.0, outcome="LOSS"),
    ])
    summary = attribution.summarize(df)
    assert summary["trade_count"] == 2
    assert summary["total_pnl"] == pytest.approx(5.0)
    assert summary["win_rate"] == pytest.approx(50.0)


def test_attribute_by_empty_dataframe_with_labels_shows_zero_rows():
    result = attribution.attribute_by(pd.DataFrame(), "score_bucket", labels=["< 60", "60-69"])
    assert list(result.index) == ["< 60", "60-69"]
    assert result.empty is False  # rows exist, just zero-valued


def test_attribute_by_labels_include_zero_trade_groups():
    df = attribution.prepare_trades([_trade(score=95)])  # only "90-100" has trades
    result = attribution.attribute_by(df, "score_bucket", labels=[b[0] for b in attribution.SCORE_BUCKETS])
    assert result.loc["90-100", "trade_count"] == 1
    assert result.loc["< 60", "trade_count"] == 0
    assert result.loc["< 60", "total_pnl"] == 0.0


def test_attribute_by_pct_of_total_pnl_partitions_to_100():
    df = attribution.prepare_trades([
        _trade(direction="BULL", pnl_usd=30.0),
        _trade(direction="BEAR", pnl_usd=10.0),
    ])
    result = attribution.attribute_by(df, "direction")
    assert result["pct_of_total_pnl"].sum() == pytest.approx(100.0)
    assert result.loc["BULL", "pct_of_total_pnl"] == pytest.approx(75.0)


def test_attribute_by_win_rate_and_avg_r_per_group():
    df = attribution.prepare_trades([
        _trade(direction="BULL", outcome="WIN", entry_fill_price=100.0, intended_stop=99.0, qty=10.0, pnl_usd=20.0),
        _trade(direction="BULL", outcome="LOSS", entry_fill_price=100.0, intended_stop=99.0, qty=10.0, pnl_usd=-10.0),
    ])
    result = attribution.attribute_by(df, "direction")
    assert result.loc["BULL", "win_rate"] == pytest.approx(50.0)
    assert result.loc["BULL", "avg_r"] == pytest.approx(0.5)  # mean of +2R and -1R


def test_build_attribution_report_has_all_dimensions():
    report = attribution.build_attribution_report([_trade()])
    assert set(report) == {"summary", "by_direction", "by_score_bucket", "by_cq", "by_ticker", "by_day_of_week"}


def test_build_attribution_report_empty_trades_does_not_crash():
    report = attribution.build_attribution_report([])
    assert report["summary"]["trade_count"] == 0
    assert list(report["by_day_of_week"].index) == attribution.DAYS_OF_WEEK
