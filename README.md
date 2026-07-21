# Strategy Performance Attribution Engine

The trade journal (Project #31) answers "how much did we make." This project answers
the more useful follow-up: which *kind* of trade is actually making it. Decomposes
realized P&L across every dimension that's genuinely on a closed trade row —
direction, the scanner's own 0-100 score, conviction quality (`cq`), ticker, and day
of week — instead of leaving that as a manual query someone has to write by hand each
time the question comes up.

Read-only against the `trades` table owned by
[spx-scanner](https://github.com/Joevue123/spx-scanner) (Project #31) — this repo
never writes to it, and never creates that table itself. On-demand/cron CLI, not a
service.

**Not in scope:** per-signal attribution (which of the scanner's 47 named signals —
`sma20`, `rsi`, `block_print`, etc. — drove a given trade). That breakdown only exists
live on the scanner's dashboard at alert time; it isn't persisted to the `trades`
table, which is exactly why
[signal-explainer](https://github.com/Joevue123/signal-explainer) (Project #45) has to
poll the dashboard in real time rather than query Postgres. Faking that join here
would mean fabricating data that doesn't exist historically, so these five dimensions
are the honest boundary.

## Setup

```bash
cp .env.example .env   # fill in DATABASE_URL
pip install -r requirements-dev.txt
```

## Usage

```bash
docker build -t strategy-performance-attribution-engine .

docker run --rm --network spx-scanner_default --env-file .env strategy-performance-attribution-engine
docker run --rm --network spx-scanner_default --env-file .env strategy-performance-attribution-engine \
  --since 2026-06-01 --until 2026-06-30 --csv out
```

```
=== Strategy Performance Attribution (2026-06-01 to 2026-06-30) ===
10 trade(s) | P&L $+2,400.00 | Win rate 60.0%

-- By scanner score --
              trade_count  total_pnl  pct_of_total_pnl  win_rate  avg_r
score_bucket
< 60                    1      -40.0             -1.67       0.0  -3.33
60-69                   3     -260.0            -10.83       0.0  -4.44
70-79                   2      900.0             37.50     100.0  13.33
80-89                   2      600.0             25.00     100.0  16.67
90-100                  2     1200.0             50.00     100.0  20.00
```

`--since`/`--until` (YYYY-MM-DD, ET) bound the exit-date range, both inclusive;
omitting both runs since-inception. `--csv <dir>` additionally writes each
per-dimension table out as its own CSV.

## How it works

1. **`db.py`** — one read-only query: closed trades whose `exit_filled_at` (converted
   to `America/New_York`) falls in the requested range — same date-boundary
   convention as Project #29's `risk_check.py` and Project #35's `db.py`, just ranged
   instead of single-day.
2. **`attribution.py`** — pandas throughout:
   - `compute_r_multiple` — identical formula to Project #35's report_data.py
     (`pnl_usd` ÷ dollar risk from entry vs. intended stop), `None` when the risk
     can't be determined.
   - Trades are bucketed by score (`< 60` through `90-100`) and by `cq`
     (nulls labeled `"Unrated"` rather than dropped).
   - `attribute_by` groups on a column and reports `trade_count`, `total_pnl`,
     `pct_of_total_pnl` (share of the *period's* total, so it can run negative or
     over 100% when some buckets are net losers), `win_rate`, and `avg_r`. Passing
     `labels` forces every named group to appear even with zero trades that
     period — same "always show the full set" convention as Project #35's
     R-multiple buckets — so a quiet bucket reads as "0 trades," not "missing."
3. **`generate_report.py`** — CLI: prints the summary line plus all five
   attribution tables, optionally writing each to CSV.

## Tests

```bash
pytest tests/ -v
```

- `test_attribution.py` — pure logic, no network/DB: R-multiple edge cases, score
  bucket boundaries (including the `None`-score and boundary-value cases), the
  zero-trade-group behavior when `labels` is passed, and that `pct_of_total_pnl`
  partitions to exactly 100% across a full set of groups.
- `test_db.py` — seeds the `trades` table exactly as Project #31 defines it in a
  real disposable Postgres at `DATABASE_URL` (point it at a disposable database, not
  production): inclusive `since`/`until` boundaries, excluding open trades, and
  native-float (not `Decimal`) row values.
- `test_generate_report.py` — full CLI flow against seeded Postgres, including the
  no-trades case and CSV output.

## Notes

- `pct_of_total_pnl` divides by the *period's* grand total P&L, not lifetime P&L —
  running the same query over a different `--since`/`--until` range can shift every
  group's percentage even if that group's own trades didn't change.
- A trade with `intended_stop == entry_fill_price` (zero risk) is excluded from
  `avg_r` the same way Project #35 excludes it from its R-multiple average — its
  P&L still counts toward `total_pnl`.
