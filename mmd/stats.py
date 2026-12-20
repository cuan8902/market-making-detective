"""The sceptic. No AI in this file on purpose: one AI checking another shares its blind spots."""
import math

import numpy as np

BLOCK_MS = 300_000   # fills within 5 minutes of each other are treated as one event, not many


def average_bps(money, notional, t):
    """Average result in bps, with a standard error that respects clusters.

    A burst of 50 fills in one second is really one piece of evidence. So we add up each
    5-minute block first and measure how much the blocks disagree with each other."""
    money, notional = np.asarray(money, float), np.asarray(notional, float)
    if len(money) == 0 or notional.sum() == 0:
        return 0.0, math.inf
    _, block = np.unique(np.asarray(t) // BLOCK_MS, return_inverse=True)
    m, n = np.bincount(block, money), np.bincount(block, notional)
    mean = m.sum() / n.sum()
    k = len(n)
    if k < 5:
        return mean * 1e4, math.inf
    se = math.sqrt(((m - mean * n) ** 2).sum() * k / (k - 1)) / n.sum()
    return mean * 1e4, se * 1e4


def normal_tail(z):
    """Chance of a result at least this extreme if nothing is going on (one-sided)."""
    return 0.5 * math.erfc(z / math.sqrt(2))


def shrink(means, ses):
    """Pulls noisy averages towards the group average (empirical Bayes).

    Someone with 5 lucky trades should not top the table. The less evidence we have on someone,
    the closer their estimate is pulled to everyone else's."""
    means, var = np.asarray(means, float), np.asarray(ses, float) ** 2
    ok = np.isfinite(var) & (var > 0)
    if ok.sum() < 2:
        return means
    w = 1 / var[ok]
    centre = np.average(means[ok], weights=w)
    # How much do people truly differ, beyond noise? (The DerSimonian-Laird estimate. Precise
    # averages count for more, so one very uncertain person can't drown out everybody else.)
    disagreement = (w * (means[ok] - centre) ** 2).sum() - (ok.sum() - 1)
    real_spread = max(disagreement / (w.sum() - (w ** 2).sum() / w.sum()), 0)
    trust = np.where(ok, real_spread / (real_spread + np.where(ok, var, 1)), 0)
    return trust * means + (1 - trust) * centre
