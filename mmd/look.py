"""A quick look at what has been recorded so far: who looks like a market maker, and who nearly does?
It only reads, so it is safe to run while the recorder is going. It doesn't touch any agent, brain or result.

Run:  python -m mmd.look                    today (UTC)
      python -m mmd.look --date 2026-12-20"""
import argparse
from datetime import datetime, timezone

from . import config, makers, split
from .load import load_day


def look(day, cfg):
    """Checks EVERY address. Returns them all, biggest first, with the rules that stop each one."""
    fills = split.split(split.maker_fills(day), day.bbo, cfg["split"]["picked_off_seconds"])
    hours = (fills.t.iloc[-1] - fills.t.iloc[0]) / 3_600_000
    rules = cfg["makers"] | {"min_fills": max(30, round(cfg["makers"]["min_fills"] * min(hours / 24, 1)))}
    everyone = makers.find_makers(fills, {"min_fills": 1, "min_maker_share": 0, "max_one_sided": 1, "min_active_share": 0, "max_makers": None})
    clock_hours = (fills.t // 3_600_000).nunique()

    def stopped_by(r):
        return [why for failed, why in [(r.fills < rules["min_fills"], "too few trades"),
                                        (r.maker_share < rules["min_maker_share"], "goes to others too often"),
                                        (r.one_sided > rules["max_one_sided"], "too one-sided"),
                                        (r.hours < rules["min_active_share"] * clock_hours, "not active enough")] if failed]
    everyone["share_of_volume"] = everyone.volume / fills.notional.sum()
    everyone["stopped_by"] = [stopped_by(r) for r in everyone.itertuples()]
    return everyone, hours, len(fills), rules["min_fills"]


def show(title, table):
    print(f"\n{title}\n{'address':12} {'trades':>7} {'volume':>7} {'waited':>7} {'one-sided':>10}")
    for address, r in zip(table.index, table.itertuples()):
        print(f"{address[:10]:12} {r.fills:7,} {r.share_of_volume:7.1%} {r.maker_share:7.0%} {r.one_sided:10.0%}   {', '.join(r.stopped_by)}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--date", default=f"{datetime.now(timezone.utc):%Y-%m-%d}")
    args = p.parse_args()
    cfg = config.load()
    table, hours, trades, needed = look(load_day(args.date), cfg)
    passed = table.stopped_by.str.len() == 0
    print(f"{args.date}: {hours:.1f} hours, {trades:,} trades, {len(table):,} addresses checked. Needs at least {needed} trades to count.")
    show("MARKET MAKERS", table[passed].head(20))
    show("BIGGEST OTHERS, and why they don't count", table[~passed].head(12))
    most = cfg["makers"]["max_makers"]
    print(f"\nMarket makers found: {passed.sum()}, with {table[passed].share_of_volume.sum():.0%} of the volume. "
          f"We want at least 5. The nightly run uses the biggest {most}.")
    if hours < 12:
        print("This is an early look. Over a short time, a real market maker can seem one-sided, so check again after a full day.")


if __name__ == "__main__":
    main()
