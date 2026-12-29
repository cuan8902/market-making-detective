"""Computer-made examples, so there is something to look at before real results exist. The web page
and the diaries both say EXAMPLE in large letters.

Run:  python -m mmd.example                     the web page
      python -m mmd.example --diaries FOLDER    three example Word diaries, covering two weeks"""
import argparse
import json
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from . import config, diary, nightly
from .brain import Brain
from .evidence import excess
from .fake_market import MAKERS, Problem, make_day, make_week
from .recorder import HEADERS


class ScriptedAI:
    """Stands in for the real AI, for free. It asks for tools in the order we wrote down, but the
    answers it gets back are real calculations."""

    def __init__(self, script):
        self.script, self.messages, self.seen = iter(script), self, []

    def create(self, **asked):
        self.seen.append(asked)
        name, given = next(self.script)
        block = SimpleNamespace(type="tool_use", name=name, input=given, id="1")
        return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=9000, output_tokens=500))


@contextmanager
def somewhere_else():
    """Works in a temporary home, so examples never touch real recordings or brains."""
    real = config.ROOT, config.RAW, config.STATE
    with tempfile.TemporaryDirectory() as tmp:
        config.ROOT, config.RAW, config.STATE = Path(tmp), Path(tmp) / "raw", Path(tmp) / "state"
        try:
            yield
        finally:
            config.ROOT, config.RAW, config.STATE = real


def save_as_recording(day, folder):
    """Writes a generated day in exactly the recorder's file format."""
    out = Path(folder) / day.date
    out.mkdir(parents=True, exist_ok=True)
    day.trades[HEADERS["trades"].split(",")].to_csv(out / "trades-08.csv", index=False)
    for feed, prices in (("bbo", day.bbo), ("binance", day.binance)):
        prices.assign(bid=prices.mid - 0.5, ask=prices.mid + 0.5)[["t", "bid", "ask"]].to_csv(out / f"{feed}-08.csv", index=False)


def web_page(cfg):
    planted = Problem("one hour", "picked_off", MAKERS[2], {"hour": "11:00"}, 0.9)
    with somewhere_else():
        for day in make_week(7, planted):
            save_as_recording(day, config.RAW)
            nightly.process_day(day.date, cfg)
        fills, _ = nightly.window(day.date, 7)
        worst = min(((excess(fills, m, {"hour": h}, "picked_off")["z"], m, h)
                     for m in fills.maker.unique() for h in fills.hour.unique()
                     if excess(fills, m, {"hour": h}, "picked_off")["z"] is not None), key=lambda x: x[0])
        brain = Brain("picked_off")
        brain.add_case(day.date, {"metric": "picked_off", "maker": worst[1], "condition": {"hour": worst[2]}, "direction": "worse",
                                  "confidence": 0.9, "claim": f"EXAMPLE: {worst[1]} gets picked off far more than usual between {worst[2]} and an hour later."})
        brain.save()
        out = nightly.results(day.date, cfg, example=True)
    path = config.DOCS / "data" / "results.json"
    path.write_text(json.dumps(out, indent=1, default=float))
    print(f"Wrote {path}. Planted: {planted.maker} at 11:00. Found: {worst[1]} at {worst[2]} (z {worst[0]})")


QUIET_NIGHT = [
    ("breakdown", {"by": "speed"}),
    ("compare", {"maker": "Maker A", "condition": {"speed": "fast"}}),
    ("finish", {"summary": "I checked whether anyone forgets to charge more when the market speeds up. When prices move fast, quoting is riskier, so "
                           "a careful market maker widens its spread (the gap between its buying and selling price). On average, they do. I tested "
                           "Maker A because it is the biggest, and it widens by about as much as the others. So I'm making no claim.",
                "worth_noticing": "", "next_time": "Check whether anyone charges too little on large trades."})]


def two_weeks(cfg):
    """One claim is made after week one, tested on week two, and unlocks the coach."""
    planted = Problem("fast markets", "picked_off", MAKERS[1], {"speed": "fast"}, 0.8)
    dates = pd.date_range("2000-01-03", periods=14).strftime("%Y-%m-%d")
    for i, d in enumerate(dates):
        save_as_recording(make_day([3, i], planted, date=d, style=3), config.RAW)
        nightly.process_day(d, cfg)
        nightly.judge_claims(d, cfg)
        if i == 6:
            nightly.run_agents(d, cfg, ScriptedAI(QUIET_NIGHT + [
                ("breakdown", {"by": "maker"}), ("breakdown", {"by": "speed", "maker": "Maker B"}),
                ("compare", {"maker": "Maker B", "condition": {"speed": "fast"}}),
                ("make_claim", {"maker": "Maker B", "condition": {"speed": "fast"}, "direction": "worse", "confidence": 0.9,
                                "claim": "Maker B gets picked off much more than the others when the market is moving fast."}),
                ("finish", {"summary": "Getting picked off means the price moves against you straight after you trade. Maker B had the worst numbers, so I looked "
                                       "for when it happens. In calm and normal markets it's fine. In fast markets it loses far more than anyone else. My "
                                       "best guess is that it updates its quotes too slowly when prices jump, so quicker traders take its old prices.",
                            "worth_noticing": "I can see that it loses in fast markets, but not why. Being slow is only a guess.",
                            "next_time": "Check whether the same few traders are behind it."})]))
    nightly.run_agents(d, cfg, ScriptedAI(QUIET_NIGHT + [
        ("breakdown", {"by": "taker", "maker": "Maker B"}),
        ("finish", {"summary": "My claim about Maker B held up on seven new days, so it's now a proven lesson. Tonight I looked at who trades with Maker B in "
                               "case a few people were behind it. It loses to many different traders, so I see no sign of one clever rival.",
                    "worth_noticing": "The gap was smaller on the new days than when I first claimed it. Part of the first number was probably luck.",
                    "next_time": "Look at large trades in fast markets together."}),
        ("try_rule", {"lesson": "picked_off-001", "condition": {"speed": "fast"}, "action": "widen", "times": 2}),
        ("try_rule", {"lesson": "picked_off-001", "condition": {"speed": "fast"}, "action": "stay_out"}),
        ("submit_rule", {"lesson": "picked_off-001", "condition": {"speed": "fast"}, "action": "widen", "times": 2, "confidence": 0.6,
                         "claim": "Quoting twice as wide in fast markets makes our market maker better off."}),
        ("finish", {"summary": "This is my first night, because the first lesson was just proven: Maker B gets picked off in fast markets. I tried two "
                               "ways to use it. One quotes twice as wide when the market is fast. The other stops quoting altogether. I sent the first, "
                               "because a market maker that stops trading isn't doing its job.",
                    "worth_noticing": "These are past days, so the result could be flattering. The next seven days are the real test.",
                    "next_time": "Try a smaller widening, if this one passes."})]))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--diaries", metavar="FOLDER")
    args = p.parse_args()
    cfg = config.load()
    if not args.diaries:
        return web_page(cfg)
    Path(args.diaries).mkdir(parents=True, exist_ok=True)
    with somewhere_else():
        two_weeks(cfg)
        for name in diary.NAMES:
            print(shutil.copy(diary.build(name, example=True), Path(args.diaries) / f"EXAMPLE-{diary.NAMES[name].replace(' ', '-')}-diary.docx"))


if __name__ == "__main__":
    main()
