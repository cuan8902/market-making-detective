"""Reads one recorded day back in, and looks up prices at any moment."""
import gzip
import shutil
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import config


@dataclass
class Day:
    date: str
    trades: pd.DataFrame    # t, side, px, sz, buyer, seller, tid
    bbo: pd.DataFrame       # t, mid     (Hyperliquid)
    binance: pd.DataFrame   # t, mid
    gaps: pd.DataFrame      # feed, start, end


def load_day(date, folder=None):
    folder = (folder or config.RAW) / date

    def read(feed):
        files = sorted(folder.glob(f"{feed}-*.csv")) + sorted(folder.glob(f"{feed}-*.csv.gz"))
        if not files:
            raise FileNotFoundError(f"No {feed} recorded on {date}")
        # A line can be half-written if we read while recording, or after a power cut. Skip those.
        rows = pd.concat([pd.read_csv(f, on_bad_lines="skip") for f in files], ignore_index=True).dropna()
        numbers = ["t", "px", "sz"] if feed == "trades" else ["t", "bid", "ask"]
        rows[numbers] = rows[numbers].apply(pd.to_numeric, errors="coerce")
        rows = rows.dropna()
        rows = rows[rows.side.isin(["A", "B"])] if feed == "trades" else rows[(rows.bid > 0) & (rows.ask >= rows.bid)]
        return rows.astype({"t": "int64"}).reset_index(drop=True)

    trades = read("trades").drop_duplicates(["t", "tid"]).sort_values("t", ignore_index=True)
    prices = []
    for feed in ("bbo", "binance"):
        p = read(feed)
        p["mid"] = (p.bid + p.ask) / 2
        prices.append(p[["t", "mid"]].sort_values("t", ignore_index=True))
    gap_file = folder / "gaps.csv"
    gaps = pd.read_csv(gap_file) if gap_file.exists() else pd.DataFrame(columns=["feed", "start", "end"])
    return Day(date, trades, *prices, gaps)


def compress_day(date, folder=None):
    """Shrinks a finished day's files to about a fifth of the size."""
    for path in ((folder or config.RAW) / date).glob("*-*.csv"):
        with open(path, "rb") as a, gzip.open(f"{path}.gz", "wb") as b:
            shutil.copyfileobj(a, b)
        path.unlink()


def price_before(prices, times):
    """The last price strictly BEFORE each time. Strict, because the price stamped at the same
    moment as a trade may already include that trade's effect."""
    i = np.searchsorted(prices.t.to_numpy(), np.asarray(times), side="left") - 1
    out = prices.mid.to_numpy()[np.maximum(i, 0)].astype(float)
    out[i < 0] = np.nan
    return out


def price_at(prices, times):
    """The latest price known AT each time."""
    i = np.searchsorted(prices.t.to_numpy(), np.asarray(times), side="right") - 1
    out = prices.mid.to_numpy()[np.maximum(i, 0)].astype(float)
    out[i < 0] = np.nan
    return out
