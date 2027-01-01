"""The one test everybody uses: the agents, the sceptic and the exam.

Question: is this market maker unusually bad (or good) in this situation?

It is not enough that Maker A loses more on large trades than on small ones, because everyone
might. It is not enough that Maker A loses more than others, because it might always do so. So:

  own gap    = Maker A in the situation  minus  Maker A the rest of the time
  usual gap  = everyone else in the situation  minus  everyone else the rest of the time
  EXCESS     = own gap minus usual gap

Economists call this difference in differences. With no situation given, it is simply the market
maker minus everyone else. Gaps are in bps, not percent: someone who always quotes wide and widens
by the same percentage as others will still show a gap."""
import math

import numpy as np
from scipy.stats import norm as bell, t as student

from .makers import CONDITIONS
from .stats import BLOCK_MS, normal_tail


def fits(fills, condition):
    keep = np.ones(len(fills), bool)
    for name, value in condition.items():
        if name not in CONDITIONS:
            raise ValueError(f"Unknown condition '{name}'. Use one of: {', '.join(CONDITIONS)}")
        keep &= (fills[name] == value).to_numpy()
    return keep


def excess(fills, maker, condition, metric):
    """Returns the gap in bps and z, which is the gap divided by its margin of error.
    z is None when there is too little independent evidence to judge at all."""
    mine = (fills.maker == maker).to_numpy()
    if not mine.any():
        raise ValueError(f"No fills for '{maker}'")
    inside = fits(fills, condition)
    groups = ([("maker_in_situation", mine & inside, 1), ("maker_otherwise", mine & ~inside, -1),
               ("others_in_situation", ~mine & inside, -1), ("others_otherwise", ~mine & ~inside, 1)]
              if condition else [("maker", mine, 1), ("others", ~mine, -1)])

    money, notional = fills[metric].to_numpy(), fills.notional.to_numpy()
    block = fills.t.to_numpy() // BLOCK_MS
    block = block - block.min()
    out, gap, push = {}, 0.0, np.zeros(block.max() + 1)
    smallest = min(int(g.sum()) for _, g, _ in groups)
    if smallest == 0:
        return {"excess_bps": 0.0, "z": None, "fewest_fills": 0}
    for name, g, sign in groups:
        total = notional[g].sum()
        mean = money[g].sum() / total
        out[name] = round(mean * 1e4, 3)
        gap += sign * mean
        # How far each 5-minute block pushes the answer away from its average. A block holding most
        # of a group's trades drags the average towards itself, which hides its own push, so we
        # divide by the share of trades NOT in that block to undo that.
        share = np.bincount(block[g], notional[g], len(push)) / total
        push += sign * np.bincount(block[g], money[g] - mean * notional[g], len(push)) / total / np.maximum(1 - share, 0.05)
    out |= {"excess_bps": round(gap * 1e4, 3), "z": fair_z(gap, push), "fewest_fills": smallest}
    return out


def fair_z(gap, push):
    """gap divided by its margin of error, toned down when there is little independent evidence.

    If three 5-minute bursts make up most of the evidence, we really have about three data points,
    however many trades were in them. 'pieces' counts how many we really have, and Student's t
    (the version of the bell curve for small samples) tones the result down to match.

    Returns None, not 0, when there are fewer than 3 pieces. 0 would mean "we looked and found no
    difference"; None means "we can't tell", which is a different answer."""
    variance = (push ** 2).sum()
    if variance <= 0:
        return None
    pieces = variance ** 2 / (push ** 4).sum()
    if pieces < 3:
        return None
    t = gap / math.sqrt(variance)
    tail = max(student.sf(abs(t), pieces), 1e-300)
    return round(math.copysign(bell.isf(tail), t), 2)


def judge(fills, case, alpha, min_fills):
    """The sceptic's verdict on one claim. 'fills' must come only from days after it was made."""
    try:
        r = excess(fills, case["maker"], case["condition"], case["metric"])
    except ValueError:                      # that market maker did not trade at all
        return "not enough data", {}
    if r["fewest_fills"] < min_fills or r["z"] is None:
        return "not enough data", r
    z = -r["z"] if case["direction"] == "worse" else r["z"]
    r["p"] = round(normal_tail(z), 5)
    return ("proven" if r["p"] < alpha else "failed"), r


def key(case):
    """Two claims with the same key are the same claim, however they are worded."""
    return (case["metric"], case["maker"], tuple(sorted(case["condition"].items())))
