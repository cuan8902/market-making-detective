"""Stage 4: our own market maker. Paper only: this file has no way to send a real order.

It quotes around the fair price and leans its quotes to bring its position back to zero, the same
idea as market_maker.py in the market-making-simulator project. New here: it trades against real
recorded trades, its quotes are half a second out of date (like everyone's), and it can be given
a rule to follow.

How we decide we got a trade: only when a real trade went straight THROUGH our price. If it only
touched our price, others were probably ahead of us in the queue. This is cautious, but it is
still an estimate, because nobody can know for certain."""
import math

import numpy as np

from .load import price_at
from .stats import normal_tail

RULE_CONDITIONS = {"binance": ["moved_against"], "speed": ["calm", "normal", "fast"],
                   "hour": [f"{h:02d}:00" for h in range(24)]}


def check_rule(rule):
    (name, value), = rule["condition"].items()      # exactly one condition
    if name not in RULE_CONDITIONS or value not in RULE_CONDITIONS[name]:
        raise ValueError("A rule needs one condition we can see before a trade: binance, speed or hour")
    if rule["action"] not in ("widen", "stay_out"):
        raise ValueError("action must be widen or stay_out")
    if rule["action"] == "widen" and not 1.2 <= rule.get("times", 0) <= 5:
        raise ValueError("times must be between 1.2 and 5")


def trade_day(day, cfg, rule=None):
    """Replays one day. Returns profit in each 5-minute block, the trade count and dollars traded."""
    c, t = cfg["coach"], day.trades.t.to_numpy()
    seen = t - int(c["latency_seconds"] * 1000)           # what we knew when we last moved our quotes
    mid = price_at(day.bbo, seen)
    move = (price_at(day.binance, seen) / price_at(day.binance, seen - 2000) - 1) * 1e4
    past = np.abs(mid / price_at(day.bbo, seen - 60_000) - 1) * 1e4
    speed = np.select([past < 2, past < 8], ["calm", "normal"], "fast")
    hour = t // 3_600_000 % 24
    buyer_came = (day.trades.side == "B").to_numpy()
    px, sz = day.trades.px.to_numpy(float), day.trades.sz.to_numpy(float)

    name, value = next(iter(rule["condition"].items())) if rule else (None, None)
    cash = position = volume = 0.0
    trades, ready = 0, {True: 0, False: 0}
    blocks = np.arange(t[0] // 300_000, t[-1] // 300_000 + 2) * 300_000
    marks, worth, j = price_at(day.bbo, blocks), np.zeros(len(blocks)), 0

    for i in range(len(t)):
        while blocks[j] <= t[i]:
            worth[j] = cash + position * (marks[j] if marks[j] == marks[j] else 0)
            j += 1
        if not mid[i] > 0 or t[i] < ready[buyer_came[i]]:
            continue
        side = -1 if buyer_came[i] else 1                  # a buyer came, so we would be selling
        width = c["half_spread_bps"]
        if rule and ((name == "speed" and speed[i] == value) or (name == "hour" and f"{hour[i]:02d}:00" == value)
                     or (name == "binance" and side * move[i] < -1)):
            if rule["action"] == "stay_out":
                continue
            width *= rule["times"]
        centre = mid[i] * (1 - c["skew_bps_per_unit"] * position / 1e4)
        quote = centre * (1 - side * width / 1e4)
        if (px[i] > quote) if side == -1 else (px[i] < quote):
            size = min(c["order_size"], sz[i])
            cash -= side * quote * size
            position += side * size
            volume += quote * size
            trades += 1
            ready[buyer_came[i]] = t[i] + c["latency_seconds"] * 1000
    worth[j:] = cash + position * price_at(day.bbo, [t[-1]])[0]
    return {"profit": np.diff(worth, prepend=0.0), "trades": trades, "volume": volume}


def compare_rule(days, cfg, rule):
    """Runs the same days with and without the rule, and asks if the difference could be luck."""
    check_rule(rule)
    gaps, without, with_rule = [], [], []
    for day in days:
        a, b = trade_day(day, cfg), trade_day(day, cfg, rule)
        gaps.append(b["profit"] - a["profit"])
        without.append(a)
        with_rule.append(b)
    gap = np.concatenate(gaps)
    se = gap.std(ddof=1) * math.sqrt(len(gap)) if len(gap) > 1 else 0.0
    z = gap.sum() / se if se > 0 else 0.0

    def total(runs):
        profit, volume = sum(r["profit"].sum() for r in runs), sum(r["volume"] for r in runs)
        return {"profit": round(float(profit), 2), "trades": sum(r["trades"] for r in runs),
                "bps_per_dollar": round(float(profit / volume * 1e4), 3) if volume else 0.0}

    return {"without": total(without), "with_rule": total(with_rule), "gain": round(float(gap.sum()), 2),
            "z": round(float(z), 2), "p": round(normal_tail(z), 4)}
