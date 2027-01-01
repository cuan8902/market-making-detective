"""Decides who counts as a market maker, and describes the moment of each fill."""
import json
import string

import numpy as np
import pandas as pd

from . import config
from .load import price_before


def find_makers(fills, rules):
    """A market maker trades a lot, on both sides, all day, and mostly lets others come to them."""
    made = fills.groupby("maker").agg(fills=("sz", "size"), volume=("notional", "sum"))
    made["net"] = (fills.s * fills.notional).groupby(fills.maker).sum()
    taken = fills.groupby("taker").notional.sum().reindex(made.index).fillna(0)
    hour = fills.t // 3_600_000
    made["hours"] = hour.groupby(fills.maker).nunique()
    made["maker_share"] = made.volume / (made.volume + taken)
    made["one_sided"] = made.net.abs() / made.volume
    ok = made[(made.fills >= rules["min_fills"])
              & (made.maker_share >= rules["min_maker_share"])
              & (made.one_sided <= rules["max_one_sided"])
              & (made.hours >= rules["min_active_share"] * hour.nunique())]
    return ok.sort_values("volume", ascending=False).head(rules["max_makers"])


def choose(fills, rules, known=()):
    """Who is kept today. Returns (addresses, how many passed today's rule).

    A newcomer must pass today's rule and be among today's biggest (find_makers). Anyone already
    on the list is kept on EVERY day they trade, whether or not they pass today. Two reasons:
      1. Otherwise a maker who drops out of today's top 10 gets no new fills, and the 7-day table
         shows its old numbers as if they were current ("frozen").
      2. Dropping a maker on the days it fails the rule is choosing data by its outcome. A maker
         that is being picked off often ends the day one-sided, so its worst days would be the
         ones we threw away."""
    passed = list(find_makers(fills, rules).index)
    traded = set(fills.maker.unique())
    stay = [a for a in known if a in traded and a not in passed]
    return passed + stay, len(passed)


def roster(path=None):
    """Every address that has ever been named, in the order it was named."""
    path = path or config.STATE / "makers.json"
    return list(json.loads(path.read_text())) if path.exists() else []


def label(addresses, path=None):
    """Gives each address a permanent name (Maker A, Maker B...) so days can be compared."""
    path = path or config.STATE / "makers.json"
    known = json.loads(path.read_text()) if path.exists() else {}
    for a in addresses:
        if a not in known:
            n, letters = len(known), string.ascii_uppercase
            known[a] = "Maker " + (letters[n] if n < 26 else letters[n // 26 - 1] + letters[n % 26])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(known, indent=1))
    return known


def describe(fills, hl, binance):
    """Adds the conditions an agent may ask about. All use only what was known before the trade."""
    f = fills.copy()
    f["hour"] = (f.t // 3_600_000 % 24).map(lambda h: f"{h:02d}:00")
    f["size"] = pd.cut(f.notional, [0, 1_000, 25_000, np.inf], labels=["small", "medium", "large"]).astype(str)
    b1, b0 = price_before(binance, f.t), price_before(binance, f.t - 2000)
    move = f.s * (b1 / b0 - 1) * 1e4         # below zero: Binance had already moved against this fill
    f["binance"] = np.select([move < -1, move > 1], ["moved_against", "moved_in_favour"], "quiet")
    past = np.abs(price_before(hl, f.t) / price_before(hl, f.t - 60_000) - 1) * 1e4
    f["speed"] = np.select([past < 2, past < 8], ["calm", "normal"], "fast")
    return f


def tidy(fills):
    """Run once on the whole window. Only traders seen often enough can be named in a claim."""
    counts = fills.taker.value_counts()
    regular = counts[counts >= MIN_TAKER_FILLS].index
    f = fills.assign(taker=fills.taker.astype(object).where(fills.taker.isin(regular), "occasional"))
    return f.astype({c: "category" for c in ["maker", *CONDITIONS]})


MIN_TAKER_FILLS = 200
CONDITIONS = ["hour", "size", "binance", "speed", "taker"]
