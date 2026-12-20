"""Fills the web page with computer-generated data, so there is something to look at before real
results exist. The page shows a large EXAMPLE banner whenever this data is on it.

Run:  python -m mmd.example"""
import json
import tempfile
from pathlib import Path

import numpy as np

from . import config, nightly
from .brain import Brain
from .evidence import excess
from .fake_market import MAKERS, Problem, make_week
from .recorder import HEADERS


def save_as_recording(day, folder):
    """Writes a generated day in exactly the recorder's file format."""
    out = Path(folder) / day.date
    out.mkdir(parents=True, exist_ok=True)
    day.trades[HEADERS["trades"].split(",")].to_csv(out / "trades-08.csv", index=False)
    for feed, prices in (("bbo", day.bbo), ("binance", day.binance)):
        prices.assign(bid=prices.mid - 0.5, ask=prices.mid + 0.5)[["t", "bid", "ask"]].to_csv(out / f"{feed}-08.csv", index=False)


def main():
    cfg, real = config.load(), (config.ROOT, config.RAW, config.STATE)
    planted = Problem("one hour", "picked_off", MAKERS[2], {"hour": "11:00"}, 0.9)
    with tempfile.TemporaryDirectory() as tmp:
        config.ROOT, config.RAW, config.STATE = Path(tmp), Path(tmp) / "raw", Path(tmp) / "state"
        try:
            for day in make_week(7, planted):
                save_as_recording(day, config.RAW)
                nightly.process_day(day.date, cfg)
            fills, _ = nightly.window(day.date, 7)
            worst = min(((excess(fills, m, {"hour": h}, "picked_off")["z"], m, h)
                         for m in fills.maker.unique() for h in fills.hour.unique()), key=lambda x: x[0])
            brain = Brain("picked_off")
            brain.add_case(day.date, {"metric": "picked_off", "maker": worst[1], "condition": {"hour": worst[2]}, "direction": "worse",
                                      "confidence": 0.9, "claim": f"EXAMPLE: {worst[1]} gets picked off far more than usual between {worst[2]} and an hour later."})
            brain.save()
            out = nightly.results(day.date, cfg, example=True)
        finally:
            config.ROOT, config.RAW, config.STATE = real
    path = config.DOCS / "data" / "results.json"
    path.write_text(json.dumps(out, indent=1, default=float))
    print(f"Wrote {path}. Planted: {planted.maker} at 11:00. Found: {worst[1]} at {worst[2]} (z {worst[0]})")


if __name__ == "__main__":
    main()
