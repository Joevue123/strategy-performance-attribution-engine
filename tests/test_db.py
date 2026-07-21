"""Seeds the `trades` table exactly as Project #31 (Trade Journal Database)
defines it -- this repo never creates that table itself -- then verifies
fetch_closed_trades's since/until ET-date-boundary filtering. Requires a
reachable Postgres at DATABASE_URL; point it at a disposable database, not
production.
"""
import psycopg2
import pytest

import db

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
    with psycopg2.connect(db.DATABASE_URL) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO trades (alpaca_order_id, ticker, direction, score, cq, qty, entry_fill_price, "
            "intended_stop, exit_fill_price, exit_filled_at, outcome, pnl_usd, status) "
            "VALUES (%s, %s, %s, %s, %s, 10, 100.0, 99.0, 101.0, %s AT TIME ZONE 'America/New_York', %s, %s, %s)",
            (order_id, ticker, direction, score, cq, exit_filled_at_et, outcome, pnl, status),
        )
        conn.commit()


@pytest.fixture(autouse=True)
def clean_table():
    with psycopg2.connect(db.DATABASE_URL) as conn, conn.cursor() as cur:
        cur.execute(TRADES_SCHEMA)
        cur.execute("DELETE FROM trades")
        conn.commit()
    yield


def test_fetches_all_closed_trades_when_no_range_given():
    _insert_trade("order-1", "SPY", "2026-07-13 15:30:00")
    _insert_trade("order-2", "QQQ", "2026-01-02 10:00:00")

    trades = db.fetch_closed_trades()

    assert len(trades) == 2


def test_since_is_inclusive_lower_bound():
    _insert_trade("order-1", "SPY", "2026-07-13 15:30:00")
    _insert_trade("order-2", "QQQ", "2026-07-12 10:00:00")

    trades = db.fetch_closed_trades(since="2026-07-13")

    assert [t["ticker"] for t in trades] == ["SPY"]


def test_until_is_inclusive_upper_bound():
    _insert_trade("order-1", "SPY", "2026-07-13 15:30:00")
    _insert_trade("order-2", "QQQ", "2026-07-14 10:00:00")

    trades = db.fetch_closed_trades(until="2026-07-13")

    assert [t["ticker"] for t in trades] == ["SPY"]


def test_since_and_until_together_bound_a_range():
    _insert_trade("order-1", "SPY", "2026-07-10 10:00:00")
    _insert_trade("order-2", "QQQ", "2026-07-13 10:00:00")
    _insert_trade("order-3", "IWM", "2026-07-20 10:00:00")

    trades = db.fetch_closed_trades(since="2026-07-11", until="2026-07-15")

    assert [t["ticker"] for t in trades] == ["QQQ"]


def test_excludes_open_trades():
    _insert_trade("order-1", "SPY", "2026-07-13 15:30:00", status="open")
    trades = db.fetch_closed_trades()
    assert trades == []


def test_returns_native_floats_not_decimal():
    _insert_trade("order-1", "SPY", "2026-07-13 15:30:00")
    trades = db.fetch_closed_trades()
    assert isinstance(trades[0]["pnl_usd"], float)
    assert isinstance(trades[0]["qty"], float)


def test_orders_by_exit_filled_at():
    _insert_trade("order-1", "QQQ", "2026-07-14 10:00:00")
    _insert_trade("order-2", "SPY", "2026-07-10 10:00:00")
    trades = db.fetch_closed_trades()
    assert [t["ticker"] for t in trades] == ["SPY", "QQQ"]


def test_no_trades_returns_empty_list():
    assert db.fetch_closed_trades() == []
