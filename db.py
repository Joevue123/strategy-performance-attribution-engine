"""Read-only against the `trades` table owned by Project #31 (Trade Journal
Database) -- this project never writes to it. Unlike Project #35's
day-scoped query, this fetches closed trades across an arbitrary exit-date
range (ET calendar dates, inclusive) since attribution is meant to run over
weeks/months of trading history, not a single day.
"""
import os
from contextlib import contextmanager

import psycopg2
import psycopg2.extras

DATABASE_URL = os.getenv("DATABASE_URL")

_FLOAT_COLUMNS = ("qty", "entry_fill_price", "intended_stop", "exit_fill_price", "pnl_usd")


@contextmanager
def _conn():
    conn = psycopg2.connect(DATABASE_URL)
    try:
        yield conn
    finally:
        conn.close()


def fetch_closed_trades(since: str | None = None, until: str | None = None) -> list[dict]:
    """since/until: YYYY-MM-DD (ET calendar date the trade's exit filled on),
    inclusive on both ends. Either or both may be omitted for an open-ended range.
    """
    clauses = ["status = 'closed'"]
    params: list[str] = []
    if since is not None:
        clauses.append("(exit_filled_at AT TIME ZONE 'America/New_York')::date >= %s")
        params.append(since)
    if until is not None:
        clauses.append("(exit_filled_at AT TIME ZONE 'America/New_York')::date <= %s")
        params.append(until)

    query = (
        "SELECT ticker, direction, score, cq, qty, entry_fill_price, intended_stop, "
        "exit_fill_price, pnl_usd, outcome, exit_filled_at "
        "FROM trades WHERE " + " AND ".join(clauses) + " ORDER BY exit_filled_at"
    )

    with _conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(query, params)
        return [
            {**row, **{col: float(row[col]) if row[col] is not None else None for col in _FLOAT_COLUMNS}}
            for row in cur.fetchall()
        ]
