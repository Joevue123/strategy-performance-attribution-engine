#!/usr/bin/env python3
"""CLI entrypoint for the strategy performance attribution engine.

    python generate_report.py                             # all closed trades, all-time
    python generate_report.py --since 2026-06-01           # closed trades from a date onward
    python generate_report.py --since 2026-06-01 --until 2026-06-30
    python generate_report.py --csv out                    # also write each per-dimension table to CSV

Meant to run on demand (or weekly/monthly via cron) once Project #31's trade
journal has settled fills -- not a service.
"""
import argparse
import os

from dotenv import load_dotenv

load_dotenv()

import attribution
import db


def generate(since: str | None = None, until: str | None = None) -> dict:
    trades = db.fetch_closed_trades(since=since, until=until)
    return attribution.build_attribution_report(trades)


def _print_section(title: str, table) -> None:
    print(f"\n-- {title} --")
    if table.empty:
        print("(no trades)")
        return
    print(table.round(2).to_string())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", help="YYYY-MM-DD (ET); defaults to all history")
    parser.add_argument("--until", help="YYYY-MM-DD (ET); defaults to today")
    parser.add_argument("--csv", help="directory to write per-dimension tables into as CSV")
    args = parser.parse_args()

    report = generate(args.since, args.until)
    summary = report["summary"]

    range_desc = f"{args.since or 'inception'} to {args.until or 'today'}"
    win_rate_str = f"{summary['win_rate']:.1f}%" if summary["win_rate"] is not None else "n/a"
    print(f"=== Strategy Performance Attribution ({range_desc}) ===")
    print(f"{summary['trade_count']} trade(s) | P&L ${summary['total_pnl']:+,.2f} | Win rate {win_rate_str}")

    _print_section("By direction", report["by_direction"])
    _print_section("By scanner score", report["by_score_bucket"])
    _print_section("By conviction quality (cq)", report["by_cq"])
    _print_section("By ticker", report["by_ticker"])
    _print_section("By day of week", report["by_day_of_week"])

    if args.csv:
        os.makedirs(args.csv, exist_ok=True)
        for name, table in report.items():
            if name == "summary" or table.empty:
                continue
            table.to_csv(os.path.join(args.csv, f"{name}.csv"))
        print(f"\nSaved per-dimension CSVs to {args.csv}/")


if __name__ == "__main__":
    main()
