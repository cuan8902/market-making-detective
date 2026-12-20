"""Makes computer-generated days for the exam, where WE decide what went wrong.

Binance's price wanders at random. Hyperliquid follows about 0.7 seconds later. Six market makers
quote, people trade with them, and we can plant one problem, or none. Nothing here is real data."""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .load import Day, price_at

HOURS = 8
DAYS = 7
MAKERS = [f"0xmaker{i}" for i in range(6)]
TAKERS = [f"0xtaker{i:03d}" for i in range(200)]


@dataclass
class Problem:
    """What we planted. kind 'none' is a day with nothing wrong."""
    kind: str = "none"
    metric: str = "picked_off"
    maker: str = ""
    condition: dict = field(default_factory=dict)
    strength: float = 0.0


def make_week(seed, problem=None, **options):
    """Seven days with the same market makers and the same problem."""
    dates = pd.date_range("2000-01-01", periods=DAYS).strftime("%Y-%m-%d")
    return [make_day([seed, i], problem, date=d, style=seed, **options) for i, d in enumerate(dates)]


def make_day(seed, problem=None, n_trades=20_000, date="2000-01-01", start_hour=8, style=0):
    """'style' fixes how wide each market maker normally quotes, so it stays the same all week."""
    rng, problem = np.random.default_rng(seed), problem or Problem()
    start = int(pd.Timestamp(date, tz="UTC").timestamp() * 1000) + start_hour * 3_600_000
    steps = HOURS * 36_000                                    # one step is 100 ms
    grid = start + np.arange(steps) * 100
    pace = np.repeat(np.exp(rng.normal(0, 0.5, steps // 6000)), 6000)      # calm and fast spells, 10 min each
    log_price = np.cumsum(rng.normal(0, 0.8e-4 * np.sqrt(0.1), steps) * pace)
    binance = 100_000 * np.exp(log_price)
    follow = np.concatenate([np.full(7, binance[0]), binance[:-7]]) * np.exp(rng.normal(0, 0.1e-4, steps))
    hl_prices, bn_prices = (pd.DataFrame({"t": grid, "mid": m}) for m in (follow, binance))

    t = np.sort(rng.integers(start + 120_000, grid[-1] - 301_000, n_trades))
    maker = rng.choice(6, n_trades, p=[.28, .22, .18, .14, .10, .08])
    popularity = 1 / np.arange(5, 205)
    taker = rng.choice(200, n_trades, p=popularity / popularity.sum())
    dollars = np.exp(rng.normal(8.3, 1.6, n_trades)).clip(50, 400_000)
    buy = rng.random(n_trades) < 0.5                          # True when the person trading against the maker buys

    mid = price_at(hl_prices, t - 1)
    b1, b0 = price_at(bn_prices, t - 1), price_at(bn_prices, t - 2001)
    move = (b1 / b0 - 1) * 1e4
    speed = np.abs(mid / price_at(hl_prices, t - 60_001) - 1) * 1e4
    later = price_at(hl_prices, t + 60_000) > mid

    # Everyone gets picked off a little by people who watch Binance.
    quick = rng.random(n_trades) < 0.10
    buy = np.where(quick, b1 > mid, buy)

    # Plant the problem.
    hour = t // 3_600_000 % 24
    inside = maker == (MAKERS.index(problem.maker) if problem.maker else -1)
    for name, value in problem.condition.items():
        inside &= {"hour": lambda: hour == int(value[:2]),
                   "size": lambda: dollars > 25_000 if value == "large" else dollars <= 1_000,
                   "speed": lambda: speed >= 8 if value == "fast" else speed < 2,
                   "taker": lambda: taker == TAKERS.index(value),
                   "binance": lambda: (np.abs(move) > 1) & ((move > 0) == later)}[name]()
    width = np.random.default_rng([style, 99]).uniform(1.4, 2.2, 6)[maker] + np.where(speed >= 8, 0.5, 0.0) + rng.uniform(-0.3, 0.3, n_trades)
    if problem.metric == "spread":
        width = np.where(inside, width * (1 - problem.strength), width)
    else:
        informed = inside & (rng.random(n_trades) < problem.strength)
        buy = np.where(informed, later, buy)

    price = mid * (1 + np.where(buy, 1, -1) * width / 1e4)
    m, k = np.array(MAKERS)[maker], np.array(TAKERS)[taker]
    trades = pd.DataFrame({"t": t, "side": np.where(buy, "B", "A"), "px": price, "sz": dollars / price,
                           "buyer": np.where(buy, k, m), "seller": np.where(buy, m, k), "tid": np.arange(n_trades)})
    return Day(date, trades, hl_prices, bn_prices, pd.DataFrame(columns=["feed", "start", "end"]))


def random_problem(rng, kind):
    maker = MAKERS[rng.integers(0, 5)]
    hour = {"hour": f"{rng.integers(8, 16):02d}:00"}
    pick = lambda low, high: round(float(rng.uniform(low, high)), 2)
    return {
        "none": lambda: Problem(),
        "too slow": lambda: Problem(kind, "picked_off", maker, {"binance": "moved_against"}, pick(.4, .95)),
        "fast markets": lambda: Problem(kind, "picked_off", maker, {"speed": "fast"}, pick(.15, .5)),
        "one hour": lambda: Problem(kind, "picked_off", maker, hour, pick(.25, .7)),
        "large trades": lambda: Problem(kind, "picked_off", maker, {"size": "large"}, pick(.12, .5)),
        "one clever trader": lambda: Problem(kind, "picked_off", maker, {"taker": TAKERS[rng.integers(0, 6)]}, pick(.5, .95)),
        "quotes too tight": lambda: Problem(kind, "spread", maker, {"speed": "fast"}, pick(.03, .2)),
        "mix of two": lambda: Problem(kind, "picked_off", maker, {"size": "large", **hour}, pick(.6, .98)),
    }[kind]()


KINDS = ["none", "too slow", "fast markets", "one hour", "large trades", "one clever trader", "quotes too tight", "mix of two"]
