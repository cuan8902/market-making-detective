"""Stage 1: save live trades and prices, all day, every day.

Three feeds are saved:
  trades   every Hyperliquid trade, with the buyer's and seller's address
  bbo      Hyperliquid's best bid and ask, each time it changes
  binance  Binance's best bid and ask, at most 10 times a second

Each feed goes to its own CSV file per hour (UTC). When a connection drops, the gap is
written to gaps.csv so later steps can ignore trades we only half saw.

Run:  python -m mmd.recorder            record until stopped
      python -m mmd.recorder --check    record 2 minutes, then report what arrived
"""
import argparse
import asyncio
import json
import ssl
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import certifi
import websockets

from . import config

HYPERLIQUID = "wss://api.hyperliquid.xyz/ws"
BINANCE = "wss://fstream.binance.com/public/ws/{symbol}@bookTicker"

HEADERS = {
    "trades": "t,side,px,sz,buyer,seller,tid",
    "bbo": "t,bid,ask",
    "binance": "t,bid,ask",
    "gaps": "feed,start,end",
}


class Writer:
    """Appends rows to data/raw/<date>/<feed>-<hour>.csv."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.open_files = {}

    def write(self, feed, t_ms, row):
        when = datetime.fromtimestamp(t_ms / 1000, timezone.utc)
        path = self.folder / f"{when:%Y-%m-%d}" / f"{feed}-{when:%H}.csv"
        current = self.open_files.get(feed)
        if current is None or current[0] != path:
            if current:
                current[1].close()
            path.parent.mkdir(parents=True, exist_ok=True)
            is_new = not path.exists()
            cut_off = not is_new and not path.read_bytes().endswith(b"\n")      # a power cut can leave half a line
            f = open(path, "a", encoding="utf-8")
            if is_new:
                f.write(HEADERS[feed])
            if is_new or cut_off:
                f.write("\n")
            self.open_files[feed] = (path, f)
        self.open_files[feed][1].write(",".join(str(x) for x in row) + "\n")

    def gap(self, feed, start_ms, end_ms):
        """A gap can cross midnight, so write it on every day it touches."""
        day = 86_400_000
        for d in range(start_ms // day, end_ms // day + 1):
            name = datetime.fromtimestamp(d * 86_400, timezone.utc).strftime("%Y-%m-%d")
            path = self.folder / name / "gaps.csv"
            path.parent.mkdir(parents=True, exist_ok=True)
            is_new = not path.exists()
            with open(path, "a", encoding="utf-8") as f:
                if is_new:
                    f.write(HEADERS["gaps"] + "\n")
                f.write(f"{feed},{start_ms},{end_ms}\n")

    def flush(self):
        for _, f in self.open_files.values():
            f.flush()


# --- turning exchange messages into rows ------------------------------------------------

def read_hyperliquid(message):
    """Yields (feed, time, row) for each useful thing in one Hyperliquid message."""
    channel, data = message.get("channel"), message.get("data")
    if channel == "trades":
        for x in data:
            buyer, seller = x["users"]
            yield "trades", x["time"], (x["time"], x["side"], x["px"], x["sz"], buyer, seller, x["tid"])
    elif channel == "bbo":
        bid, ask = data["bbo"]
        if bid and ask:
            yield "bbo", data["time"], (data["time"], bid["px"], ask["px"])


def read_binance(message):
    if "b" in message and "a" in message:
        t = message.get("T") or message.get("E")
        yield "binance", t, (t, message["b"], message["a"])


def last_recorded(folder, feeds):
    """When did we last save anything from these feeds? Lets a restart be written down as a gap."""
    for day in sorted((d for d in Path(folder).glob("20*-*-*") if d.is_dir()), reverse=True):
        times = []
        for feed in feeds:
            files = sorted(day.glob(f"{feed}-*.csv"))
            if files:
                last_line = files[-1].read_text().splitlines()[-1]
                if last_line.split(",")[0].isdigit():
                    times.append(int(last_line.split(",")[0]))
        if times:
            return max(times)
    return None


# --- staying connected ------------------------------------------------------------------

def secure(url):
    """Checks we're really talking to the exchange. It uses certifi's list of trusted
    certificates, because Python on a Mac often comes without one."""
    return ssl.create_default_context(cafile=certifi.where()) if url.startswith("wss://") else None


async def listen(name, url, subscribe, reader, writer, feeds, min_gap_ms=0, ping=None):
    """Connects, reads for ever, and reconnects after any problem. Any silence over 5 seconds is
    written down as a gap, including the time the recorder was switched off."""
    last_seen = last_recorded(writer.folder, feeds)
    last_saved = {}
    wait = 1
    while True:
        try:
            async with websockets.connect(url, ssl=secure(url), ping_interval=20, ping_timeout=20) as ws:
                for s in subscribe:
                    await ws.send(json.dumps(s))
                last_ping = time.time()
                while True:
                    raw = await asyncio.wait_for(ws.recv(), timeout=30)
                    now = int(time.time() * 1000)
                    if last_seen is not None and now - last_seen > 5000:
                        writer.gap(name, last_seen, now)
                        print(f"{name}: gap of {(now - last_seen) / 1000:.0f}s", flush=True)
                    last_seen, wait = now, 1
                    for feed, t, row in reader(json.loads(raw)):
                        if min_gap_ms and t - last_saved.get(feed, 0) < min_gap_ms:
                            continue
                        last_saved[feed] = t
                        writer.write(feed, t, row)
                    if ping and time.time() - last_ping > 30:
                        await ws.send(json.dumps(ping))
                        last_ping = time.time()
        except asyncio.CancelledError:
            raise
        except Exception as problem:
            print(f"{name}: {type(problem).__name__}: {problem}. Retrying in {wait}s", flush=True)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 60)


async def record(folder, cfg, seconds=None, urls=None):
    urls = urls or {}
    coin, symbol = cfg["market"]["coin"], cfg["market"]["binance_symbol"]
    writer = Writer(folder)
    subscribe = [{"method": "subscribe", "subscription": {"type": kind, "coin": coin}}
                 for kind in ("trades", "bbo")]
    tasks = [
        asyncio.create_task(listen("hyperliquid", urls.get("hyperliquid", HYPERLIQUID), subscribe,
                                   read_hyperliquid, writer, ["trades", "bbo"], ping={"method": "ping"})),
        asyncio.create_task(listen("binance", urls.get("binance", BINANCE.format(symbol=symbol)), [],
                                   read_binance, writer, ["binance"], min_gap_ms=100)),
    ]
    end = time.time() + seconds if seconds else None
    try:
        while end is None or time.time() < end:
            await asyncio.sleep(1)
            writer.flush()
    finally:
        for task in tasks:
            task.cancel()
        writer.flush()


def check(cfg):
    """Two-minute test: does each feed arrive, and do we understand the 'side' letter?"""
    import pandas as pd

    from .load import price_before
    print("Recording for 2 minutes...", flush=True)
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(record(folder, cfg, seconds=120))
        frames = {}
        for feed in ("trades", "bbo", "binance"):
            files = sorted(Path(folder).glob(f"*/{feed}-*.csv"))
            frames[feed] = pd.concat(map(pd.read_csv, files)) if files else pd.DataFrame()
            print(f"{feed:8} {len(frames[feed]):6} rows   {'OK' if len(frames[feed]) else 'NOTHING ARRIVED'}")
        trades, bbo = frames["trades"], frames["bbo"].sort_values("t") if len(frames["bbo"]) else frames["bbo"]
        if len(trades) and len(bbo):
            trades = trades[trades.t > bbo.t.min()]
            mid = price_before(bbo.assign(mid=(bbo.bid + bbo.ask) / 2), trades.t)
            agree = (((trades.px > mid) & (trades.side == "B")) | ((trades.px < mid) & (trades.side == "A"))).mean()
            print(f"side letter: {agree:.0%} of trades fit 'B means the buyer came to the seller'"
                  f"   {'OK' if agree > 0.8 else 'LOOK AT THIS BEFORE GOING ON'}")
            print(f"different addresses seen: {pd.concat([trades.buyer, trades.seller]).nunique()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    settings = config.load()
    check(settings) if args.check else asyncio.run(record(config.RAW, settings))
