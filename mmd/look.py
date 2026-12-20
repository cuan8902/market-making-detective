"""A quick look at what has been recorded so far: who looks like a market maker, and who nearly does?
It only reads. It doesn't touch any agent, brain or result.

Run:  python -m mmd.look                    today (UTC)
      python -m mmd.look --date 2026-12-20"""
import argparse
from datetime import datetime, timezone

from . import config, makers, split
from .load import load_day


def look(day, cfg):
    """Returns the 15 busiest addresses, and which rule stops each one from counting."""
    fills = split.split(split.maker_fills(day), day.bbo, cfg["split"]["picked_off_seconds"])
    hours = (fills.t.iloc[-1] - fills.t.iloc[0]) / 3_600_000
    rules = cfg["makers"] | {"min_fills": max(30, round(cfg["makers"]["min_fills"] * min(hours / 24, 1)))}
    everyone = makers.find_makers(fills, {"min_fills": 1, "min_maker_share": 0, "max_one_sided": 1, "min_active_share": 0, "max_makers": 15})
    total = fills.notional.sum()

    def stopped_by(r):
        return [why for failed, why in [(r.fills < rules["min_fills"], "too few trades"),
                                        (r.maker_share < rules["min_maker_share"], "goes to others too often"),
                                        (r.one_sided > rules["max_one_sided"], "too one-sided"),
                                        (r.hours < rules["min_active_share"] * (fills.t // 3_600_000).nunique(), "not active enough")] if failed]
    everyone["share_of_volume"] = everyone.volume / total
    everyone["stopped_by"] = [stopped_by(r) for r in everyone.itertuples()]
    return everyone, hours, len(fills), rules["min_fills"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--date", default=f"{datetime.now(timezone.utc):%Y-%m-%d}")
    args = p.parse_args()
    table, hours, trades, needed = look(load_day(args.date), config.load())
    print(f"{args.date}: {hours:.1f} hours, {trades:,} trades. Needs at least {needed} trades to count.\n")
    print(f"{'address':12} {'trades':>7} {'volume':>7} {'waited':>7} {'one-sided':>10}   market maker?")
    for address, r in zip(table.index, table.itertuples()):
        print(f"{address[:10]:12} {r.fills:7,} {r.share_of_volume:7.1%} {r.maker_share:7.0%} {r.one_sided:10.0%}   "
              f"{'YES' if not r.stopped_by else 'no: ' + ', '.join(r.stopped_by)}")
    print(f"\nMarket makers found: {sum(not s for s in table.stopped_by)}. We want at least 5.")


if __name__ == "__main__":
    main()
