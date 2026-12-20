"""Stage 2: the profit split. The heart of the project, and the part to know by heart.

A market maker trades at price px. Let s = +1 if it bought, -1 if it sold. Then:

  m0 = fair price just before the trade
  m1 = fair price 60 seconds later
  m2 = fair price at the end of the day

  spread      = s * (m0 - px) * size    what it earned for quoting away from fair
  picked_off  = s * (m1 - m0) * size    what the price did to it straight afterwards
  inventory   = s * (m2 - m1) * size    what holding the position did after that
  total       = s * (m2 - px) * size

Add the first three and m0 and m1 cancel, leaving the total. So every cent sits in exactly one
place, which is why two agents can never be working on the same money.

Not included: exchange fees and rebates, positions carried in from yesterday, and hedges on
other exchanges. Because of hidden hedges we report inventory but never judge anyone on it.
"""
import numpy as np
import pandas as pd

from .load import price_at, price_before

PARTS = ["spread", "picked_off", "inventory"]


def maker_fills(day):
    """One row per trade, seen from the side that was resting in the book (the maker).
    side 'B' means a buyer came to the seller, so the seller was the maker, and the reverse for 'A'."""
    t = day.trades
    buyer_came = t.side.to_numpy() == "B"
    return pd.DataFrame({
        "t": t.t,
        "maker": np.where(buyer_came, t.seller, t.buyer),
        "taker": np.where(buyer_came, t.buyer, t.seller),
        "s": np.where(buyer_came, -1, 1),
        "px": t.px.astype(float),
        "sz": t.sz.astype(float),
    })


def split(fills, prices, seconds=60, end=None):
    """Adds spread, picked_off, inventory and total (all in dollars) to each fill."""
    end = prices.t.iloc[-1] if end is None else end
    f = fills.copy()
    f["m0"] = price_before(prices, f.t)
    m1 = price_at(prices, np.minimum(f.t + seconds * 1000, end))
    m2 = price_at(prices, [end])[0]
    f["spread"] = f.s * (f.m0 - f.px) * f.sz
    f["picked_off"] = f.s * (m1 - f.m0) * f.sz
    f["inventory"] = f.s * (m2 - m1) * f.sz
    f["total"] = f.s * (m2 - f.px) * f.sz
    f["notional"] = f.px * f.sz
    return f.dropna(subset=["m0"]).reset_index(drop=True)


def drop_gaps(fills, gaps, seconds=60):
    """Removes fills whose first 60 seconds overlap a moment when a feed was down."""
    bad = np.zeros(len(fills), bool)
    for g in gaps.itertuples():
        bad |= ((fills.t + seconds * 1000 >= g.start) & (fills.t - 2000 <= g.end)).to_numpy()
    return fills[~bad].reset_index(drop=True), float(bad.mean()) if len(fills) else 0.0


def after_trade_curve(fills, prices, horizons):
    """Average result (in bps) at each number of seconds after the trade, spread not included."""
    end = prices.t.iloc[-1]
    out = {}
    for h in horizons:
        m = price_at(prices, np.minimum(fills.t + h * 1000, end))
        out[h] = (fills.s * (m - fills.m0) * fills.sz).sum() / fills.notional.sum() * 1e4
    return out
