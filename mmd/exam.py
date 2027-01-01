"""The exam: can anyone find the problem we planted, and stay quiet when there isn't one?

  python -m mmd.exam                    score the simple rules (free, takes 15 to 30 minutes)
  python -m mmd.exam --ai --cases 5     score the AI agents too (costs a little; stops at the budget)
  python -m mmd.exam --final [--ai]     the final paper. It can only be sat once by each side.
"""
import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from . import ai, config, makers, split
from .brain import Brain
from .evidence import excess
from .fake_market import KINDS, make_week, random_problem
from .stats import normal_tail
from .team import check_no_overlap


def prepare(days, cfg):
    """The same steps the real nightly run takes."""
    parts, known = [], []
    for day in days:
        fills = split.split(split.maker_fills(day), day.bbo, cfg["split"]["picked_off_seconds"])
        chosen, _ = makers.choose(fills, cfg["makers"], known)
        known += [a for a in chosen if a not in known]
        parts.append(makers.describe(fills[fills.maker.isin(chosen)], day.bbo, day.binance))
    return makers.tidy(pd.concat(parts, ignore_index=True))


def simple_rules(fills):
    """The opponent. It tries every market maker in every single situation, and speaks up only if
    the strongest result would be rare (1 in 100) even after trying that many times."""
    tried, best = 0, None
    for metric in ("picked_off", "spread"):
        for maker in fills.maker.unique():
            for name in makers.CONDITIONS:
                for value in fills[name].unique():
                    if value == "occasional":
                        continue
                    r = excess(fills, maker, {name: value}, metric)
                    if r["fewest_fills"] < 30:
                        continue
                    tried += 1
                    if r["z"] is not None and r["z"] < 0 and (best is None or r["z"] < best[0]):
                        best = (r["z"], {"metric": metric, "maker": maker, "condition": {name: value}})
    if best and normal_tail(-best[0]) * tried < 0.01:
        return best[1]
    return None


def ai_agents(fills, client, cfg, case_number):
    """Both investigators sit the same paper, each with an empty brain. Their surest claim counts."""
    claims = []
    for name in ("spread", "picked_off"):
        empty = Brain(name, config.STATE / "exam" / str(case_number))
        empty.data = {"cases": [], "notes": []}
        made, _, _ = ai.investigate(name, fills, "exam", client, cfg, brain=empty)
        claims += [c for c in made if c["direction"] == "worse"]
    return max(claims, key=lambda c: c["confidence"]) if claims else None


def mark(problem, answer):
    if problem.kind == "none":
        return "right" if answer is None else "false alarm"
    if answer is None:
        return "missed"
    if answer["maker"] != problem.maker or answer["metric"] != problem.metric:
        return "wrong"
    return "right" if answer["condition"] == problem.condition else "half right"


def one_case(name, kind, i, seed, cfg):
    """Sets one question, gets one answer, marks it. The seed fixes the paper, so everyone
    gets exactly the same questions."""
    number = seed * 1_000_000 + KINDS.index(kind) * 1000 + i
    problem = random_problem(np.random.default_rng(number), kind)
    fills = prepare(make_week(number, problem), cfg)
    if name == "simple_rules":
        return kind, mark(problem, simple_rules(fills))
    import anthropic
    return kind, mark(problem, ai_agents(fills, anthropic.Anthropic(), cfg, number))


def sit(name, cfg, cases_each, seed):
    jobs = [(name, kind, i, seed, cfg) for kind in KINDS for i in range(cases_each)]
    results = {kind: {} for kind in KINDS}
    workers = 1 if name == "ai_agents" else os.cpu_count()      # one at a time, so the budget is respected
    with ProcessPoolExecutor(workers) as pool:
        for kind, verdict in pool.map(one_case, *zip(*jobs)):
            results[kind][verdict] = results[kind].get(verdict, 0) + 1
    planted = [r for kind, r in results.items() if kind != "none"]
    return {"cases_each": cases_each, "by_kind": results,
            "found": round(sum(r.get("right", 0) for r in planted) / (cases_each * len(planted)), 3),
            "false_alarms": round(results["none"].get("false alarm", 0) / cases_each, 3)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ai", action="store_true")
    p.add_argument("--final", action="store_true")
    p.add_argument("--cases", type=int, default=20)
    args = p.parse_args()
    cfg = config.load()
    check_no_overlap()
    path = config.DOCS / "data" / "exam.json"
    book = json.loads(path.read_text()) if path.exists() else {}
    paper = "final" if args.final else "practice"
    for name in ["simple_rules"] + (["ai_agents"] if args.ai else []):
        if args.final and name in book.get("final", {}):
            print(f"{name} has already sat the final paper. Once only.")
            continue
        result = sit(name, cfg, args.cases, seed=2 if args.final else 1)
        if name == "ai_agents":
            result["model"] = cfg["ai"]["model"]
            if ai.spent_this_month() >= cfg["ai"]["monthly_budget_usd"]:
                print("The budget ran out part-way, so this AI score is not saved.")
                continue
        book.setdefault(paper, {})[name] = result
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(book, indent=1))
        print(f"\n{name} ({paper} paper): found {result['found']:.0%} of planted problems, "
              f"false alarms on {result['false_alarms']:.0%} of quiet days")
        for kind, r in result["by_kind"].items():
            print(f"  {kind:18} {r}")


if __name__ == "__main__":
    main()
