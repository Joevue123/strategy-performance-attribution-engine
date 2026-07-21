"""Full CLI flow against a seeded, disposable Postgres. Requires a reachable
Postgres at DATABASE_URL; point it at a disposable database, not production.
"""
import os
import sys

import psycopg2
import pytest

import generate_report

TRADES_SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    id               BIGSERIAL PRIMARY KEY,
    alpaca_order_id  TEXT UNIQUE NOT NULL,
    ticker           TEXT NOT NULL,
    direction        TEXT NOT NULL,
    score            INT,
    cq               TEXT,
    qty              NUMERIC,
    entry_fill_price NUMERIC,
    intended_stop    NUMERIC,
    exit_fill_price  NUMERIC,
    exit_filled_at   TIMESTAMPTZ,
    outcome          TEXT,
    pnl_usd          NUMERIC,
    status           TEXT NOT NULL DEFAULT 'open'
);
"""


def _insert_trade(order_id, ticker, exit_filled_at_et, status="closed", outcome="WIN", pnl=100.0,
                   score=75, cq="A", direction="BULL"):
    with psycopg2.connect(os.getenv("DATABASE_URL")) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO trades (alpaca_order_id, ticker, direction, score, cq, qty, entry_fill_price, "
            "intended_stop, exit_fill_price, exit_filled_at, outcome, pnl_usd, status) "
            "VALUES (%s, %s, %s, %s, %s, 10, 100.0, 99.0, 101.0, %s AT TIME ZONE 'America/New_York', %s, %s, %s)",
            (order_id, ticker, direction, score, cq, exit_filled_at_et, outcome, pnl, status),
        )
        conn.commit()


@pytest.fixture(autouse=True)
def clean_table():
    with psycopg2.connect(os.getenv("DATABASE_URL")) as conn, conn.cursor() as cur:
        cur.execute(TRADES_SCHEMA)
        cur.execute("DELETE FROM trades")
        conn.commit()
    yield


def test_generate_returns_full_report_shape():
    _insert_trade("order-1", "SPY", "2026-07-13 15:30:00", pnl=50.0, score=85, cq="A")
    _insert_trade("order-2", "QQQ", "2026-07-14 10:00:00", pnl=-20.0, outcome="LOSS", score=55, cq=None)

    report = generate_report.generate()

    assert report["summary"]["trade_count"] == 2
    assert report["summary"]["total_pnl"] == pytest.approx(30.0)
    assert report["by_score_bucket"].loc["80-89", "trade_count"] == 1
    assert report["by_cq"].loc["Unrated", "trade_count"] == 1


def test_generate_respects_since_until():
    _insert_trade("order-1", "SPY", "2026-06-01 10:00:00", pnl=10.0)
    _insert_trade("order-2", "QQQ", "2026-07-13 10:00:00", pnl=20.0)

    report = generate_report.generate(since="2026-07-01")

    assert report["summary"]["trade_count"] == 1
    assert report["summary"]["total_pnl"] == pytest.approx(20.0)


def test_main_prints_summary_and_writes_csv(capsys, tmp_path, monkeypatch):
    _insert_trade("order-1", "SPY", "2026-07-13 15:30:00", pnl=50.0)

    csv_dir = str(tmp_path / "out")
    monkeypatch.setattr(sys, "argv", ["generate_report.py", "--csv", csv_dir])

    generate_report.main()

    captured = capsys.readouterr()
    assert "Strategy Performance Attribution" in captured.out
    assert "1 trade(s)" in captured.out
    assert os.path.exists(os.path.join(csv_dir, "by_direction.csv"))


def test_main_handles_no_trades(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["generate_report.py"])

    generate_report.main()

    captured = capsys.readouterr()
    assert "0 trade(s)" in captured.out
    assert "(no trades)" in captured.out
