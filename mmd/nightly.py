"""What happens every night, with nobody at the keyboard.

  1. Turn yesterday's recording into a table of fills, with the profit split.
  2. The sceptic tests every claim that is 7 days old.
  3. The spread and picked-off agents each investigate the last 7 days.
  4. The coach suggests a rule, if it has been unlocked.
  5. Each agent's Word diary gets a new entry.
  6. Save the diaries, and ask for your approval, in the PRIVATE repo. Nothing goes public without it.

Run:  python -m mmd.nightly                    yesterday (UTC)
      python -m mmd.nightly --date 2027-01-15
      python -m mmd.nightly --no-ai            the numbers only
"""
import argparse
import json
import traceback
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from . import ai, coach, config, diary, makers, paper, split, stats
from .brain import Brain
from .evidence import excess, judge, key
from .load import compress_day, load_day, price_at
from .team import TEAM, check_no_overlap

INVESTIGATORS = ["spread", "picked_off"]


def day_before(date, n):
    return (datetime.fromisoformat(date) - timedelta(days=n)).strftime("%Y-%m-%d")


def fills_path(date):
    return config.ROOT / "data" / "fills" / f"{date}.pkl.gz"


def process_day(date, cfg):
    """Step 1. Keeps only market makers, under their permanent labels."""
    day = load_day(date)
    sec = cfg["split"]["picked_off_seconds"]
    fills = split.split(split.maker_fills(day), day.bbo, sec)
    fills, lost = split.drop_gaps(fills, day.gaps, sec)
    chosen, passed = makers.choose(fills, cfg["makers"], makers.roster())
    names = makers.label(chosen)
    f = fills[fills.maker.isin(chosen)].copy()
    f = makers.describe(f, day.bbo, day.binance)
    end = day.bbo.t.iloc[-1]
    for h in cfg["split"]["horizons"]:
        f[f"after_{h}"] = f.s * (price_at(day.bbo, np.minimum(f.t + h * 1000, end)) - f.m0) * f.sz
    f["maker"] = f.maker.map(names)
    f["taker"] = f.taker.str[:10]
    path = fills_path(date)
    path.parent.mkdir(parents=True, exist_ok=True)
    f.to_pickle(path)
    note = {"date": date, "trades": len(day.trades), "makers": len(chosen),
            "passed_today": passed, "kept_from_before": len(chosen) - passed, "lost_to_gaps": round(lost, 4)}
    (path.parent / f"{date}.json").write_text(json.dumps(note))
    compress_day(date)
    return note


def window(last_date, days):
    """All fills from the 'days' days ending on last_date. Missing days are simply skipped."""
    dates = [d for d in (day_before(last_date, i) for i in reversed(range(days))) if fills_path(d).exists()]
    if not dates:
        return None, []
    return makers.tidy(pd.concat([pd.read_pickle(fills_path(d)) for d in dates], ignore_index=True)), dates


def judge_claims(date, cfg):
    """Step 2. Each claim gets one verdict, 7 days after it was made, from those 7 days only."""
    proof = cfg["proof"]
    wait = proof["judge_after_days"]
    verdicts = []
    for name in INVESTIGATORS:
        brain = Brain(name)
        for case in brain.cases("waiting"):
            if day_before(date, wait) < case["made_on"]:
                continue
            last = (datetime.fromisoformat(case["made_on"]) + timedelta(days=wait)).strftime("%Y-%m-%d")
            fills, dates = window(last, wait)
            if fills is None or len(dates) < wait - 2:
                case["status"], case["result"] = "not enough data", {}
            else:
                case["status"], case["result"] = judge(fills, case, proof["alpha"], proof["min_fills"])
            case["tested_on"] = date
            verdicts.append(case)
        brain.save()
    return verdicts


def judge_rules(date, cfg):
    """The same, for the coach's rules: did our paper market maker really do better?"""
    wait, brain = cfg["proof"]["judge_after_days"], Brain("coach")
    for case in brain.cases("waiting"):
        if day_before(date, wait) < case["made_on"]:
            continue
        first = datetime.fromisoformat(case["made_on"]) + timedelta(days=1)
        days = recorded_days([(first + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(wait)])
        if len(days) < wait - 2:
            case["status"] = "not enough data"
        else:
            case["result"] = paper.compare_rule(days, cfg, case["rule"])
            case["status"] = "proven" if case["result"]["p"] < cfg["proof"]["alpha"] else "failed"
        case["tested_on"] = date
    brain.save()


def recorded_days(dates):
    out = []
    for d in dates:
        try:
            out.append(load_day(d))
        except FileNotFoundError:
            pass
    return out


def run_agents(date, cfg, client):
    """Steps 3 to 5. If one agent breaks, the others still run, and its diary says what went wrong."""
    fills, dates = window(date, 7)
    note = json.loads(fills_path(date).with_name(f"{date}.json").read_text())
    facts = [f"Looked at {len(fills):,} trades by {fills.maker.nunique()} market makers over {len(dates)} day{'s' * (len(dates) > 1)}.",
             f"The newest day had {note['trades']:,} trades. " + (f"{note['lost_to_gaps']:.1%} were ignored because a connection had dropped."
                                                                  if note["lost_to_gaps"] else "The recording had no gaps.")]
    report, taken = {}, {key(c) for n in INVESTIGATORS for c in Brain(n).cases("waiting")}

    def one_night(name, work):
        before, claims, log, problem, seen = ai.spent_this_month(), [], [], None, None
        try:
            claims, log, brain, seen = work()
            brain.save()
            report[name] = {"claims": [c["id"] for c in claims], "steps": len(log), "tools": [e.get("tool", "stopped") for e in log],
                            "finished": any(e.get("tool") == "finish" for e in log)}
            if not report[name]["finished"]:
                problem = "It stopped before writing its own summary tonight."
        except Exception as e:
            report[name] = {"error": traceback.format_exc(limit=3), "error_type": type(e).__name__}
            problem = f"Something broke tonight ({type(e).__name__}), so there is no full entry. The other agents weren't affected."
        report[name]["cost_usd"] = round(ai.spent_this_month() - before, 4)
        diary.add_day(name, date, log, claims, seen, [*facts, f"AI cost tonight: ${report[name]['cost_usd']:.3f}."], problem)
        return claims

    for name in INVESTIGATORS:
        def work():
            claims, log, brain = ai.investigate(name, fills, date, client, cfg, taken)
            return claims, log, brain, fills[["t", "maker", "notional", TEAM[name]["owns"], *makers.CONDITIONS]]
        taken |= {key(c) for c in one_night(name, work)}

    lessons = [c for n in INVESTIGATORS for c in Brain(n).cases("proven")]
    if len(lessons) < cfg["coach"]["unlock_after_lessons"]:
        report["coach"] = {"waiting": "no proven lessons yet"}
        diary.add_day("coach", date, [], problem="Still switched off. It starts when the first claim is proven, which takes at least 7 days.")
        return save_night(date, report)

    def work():
        log, brain = coach.coach(recorded_days(dates), lessons, date, client, cfg)
        return [c for c in brain.data["cases"] if c["made_on"] == date], log, brain, None
    one_night("coach", work)
    return save_night(date, report)


def night_path(date):
    return config.STATE / "nights" / f"{date}.json"


def save_night(date, report):
    """Keeps a record of what each agent did tonight, for the dashboard. It stays on the server;
    only the safe parts (no error messages) go into results.json."""
    path = night_path(date)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=1))
    return report


def overnight(date, cases):
    """The dashboard's 'last night' cards: what each agent did, in a form that is safe to publish.
    Error messages are left out on purpose, because they can show file paths on the server."""
    report = json.loads(night_path(date).read_text()) if night_path(date).exists() else {}
    out = {}
    for name in TEAM:
        r = report.get(name, {})
        status = ("broke" if "error" in r else "switched off" if "waiting" in r
                  else "ran" if "steps" in r else "did not run")
        out[name] = {"status": status, "steps": r.get("steps", 0), "tools": r.get("tools", []),
                     "finished": r.get("finished", False), "error_type": r.get("error_type"), "cost_usd": r.get("cost_usd"),
                     "claims_made": [c["id"] for c in cases if c["agent"] == name and c["made_on"] == date],
                     "claims_tested": [c["id"] for c in cases if c["agent"] == name and c["tested_on"] == date]}
    return out


HOURS = [f"{h:02d}:00" for h in range(24)]


def hour_by_hour(g):
    """One maker's day in 24 rows. Dollars are before fees. 'edge_bps' is how far from the fair price
    its trades were, on average: the nearest we can get to its quotes, because we only see trades."""
    by = g.groupby("hour", observed=True)
    sums = by[["spread", "picked_off", "notional"]].sum()
    counts = by.size()
    rows = []
    for h in HOURS:
        n = int(counts.get(h, 0))
        if n == 0:
            rows.append({"hour": h, "fills": 0, "volume": 0, "spread": 0.0, "picked_off": 0.0, "edge_bps": None})
            continue
        s = sums.loc[h]
        rows.append({"hour": h, "fills": n, "volume": round(float(s.notional)), "spread": round(float(s.spread), 2),
                     "picked_off": round(float(s.picked_off), 2), "edge_bps": round(float(s.spread / s.notional * 1e4), 3)})
    return rows


def day_story(date):
    """The dashboard's day view: each market maker, hour by hour, on the newest day only."""
    path = fills_path(date)
    if not path.exists():
        return None
    f = pd.read_pickle(path)
    note = json.loads(path.with_name(f"{date}.json").read_text())
    makers_today = {"All market makers": hour_by_hour(f)}
    makers_today |= {str(n): hour_by_hour(g) for n, g in f.groupby("maker", observed=True)}
    return {"date": date, "lost_to_gaps": note["lost_to_gaps"], "makers": makers_today}


def landscape(fills, seconds):
    """The 3D graph: average result in bps, by hour of the day and seconds after the trade."""
    return [{"hour": hour, "fills": len(g),
             "bps": [round(float(g[f"after_{h}"].sum() / g.notional.sum() * 1e4), 3) for h in seconds]}
            for hour, g in fills.groupby("hour", observed=True) if len(g) >= 100]


def results(date, cfg, example=False):
    """Step 5. Everything the web page needs, in one file."""
    fills, dates = window(date, 7)
    rows, table = cfg["split"]["horizons"], []
    for name, g in fills.groupby("maker", observed=True):
        spread, _ = stats.average_bps(g.spread, g.notional, g.t)
        picked, se = stats.average_bps(g.picked_off, g.notional, g.t)
        table.append({"maker": name, "fills": len(g), "volume": round(float(g.notional.sum())),
                      "spread_bps": round(spread, 3), "picked_off_bps": round(picked, 3), "plus_minus": se})
    for row, fair in zip(table, stats.shrink([r["picked_off_bps"] for r in table], [r["plus_minus"] for r in table])):
        row["picked_off_fair_bps"] = round(float(fair), 3)
        row["plus_minus"] = round(row["plus_minus"], 3) if np.isfinite(row["plus_minus"]) else None
    # Only name someone in the headline if the gap is far too big to be luck.
    zs = [(z, r["maker"]) for r in table if (z := excess(fills, r["maker"], {}, "picked_off")["z"]) is not None]
    z, worst = min(zs) if len(table) > 1 and zs else (0, None)
    surface = {"All market makers": landscape(fills, rows)}
    surface |= {n: landscape(g, rows) for n, g in fills.groupby("maker", observed=True)}
    cases = [{"agent": n, **{k: c.get(k) for k in ("id", "made_on", "tested_on", "claim", "confidence", "status")}}
             for n in TEAM for c in Brain(n).cases()]
    tested = [c for c in cases if c["status"] in ("proven", "failed")]
    out = {"example": example, "coin": cfg["market"]["coin"], "up_to": date, "days": len(dates),
           "stands_out": worst if z < -3 else None,
           "makers": sorted(table, key=lambda r: -r["volume"]), "seconds": rows, "surface": surface,
           "cases": cases[::-1],
           "score": {"tested": len(tested), "proven": sum(c["status"] == "proven" for c in tested),
                     "expected_by_luck": round(len(tested) * cfg["proof"]["alpha"], 2)},
           "brains": {n: Brain(n).how_sure_vs_how_right() for n in TEAM},
           "day": day_story(date), "overnight": overnight(date, cases)}
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--date", default=(datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d"))
    p.add_argument("--no-ai", action="store_true")
    p.add_argument("--no-publish", action="store_true")
    args = p.parse_args()
    cfg = config.load()
    check_no_overlap()
    if fills_path(args.date).exists():
        # Investigating the same day twice could make the same claims twice, so only publish again.
        print("This day is already done. Skipping to the approval request.")
    else:
        print("day:", process_day(args.date, cfg))
        verdicts = judge_claims(args.date, cfg)
        judge_rules(args.date, cfg)
        print("verdicts:", [(v["id"], v["status"]) for v in verdicts])
        if not args.no_ai:
            import anthropic
            print("agents:", json.dumps(run_agents(args.date, cfg, anthropic.Anthropic()), indent=1))
            print(f"AI spending this month: ${ai.spent_this_month():.2f}")
    for name in TEAM:
        diary.build(name)
    out = config.STATE / "outbox" / "results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results(args.date, cfg), indent=1))
    if not args.no_publish:
        from . import publish
        print("diaries:", publish.save_diaries(args.date))
        print("approval request:", publish.ask_for_approval(args.date))


if __name__ == "__main__":
    main()
