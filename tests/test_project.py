"""Run with: pytest"""
import asyncio
import json
import re
import subprocess
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import websockets
from docx import Document

from mmd import ai, coach, config, diary, exam, look, makers, nightly, paper, publish, recorder, split, team
from mmd.brain import Brain
from mmd.evidence import excess, judge
from mmd.example import ScriptedAI, save_as_recording
from mmd.fake_market import MAKERS, Problem, make_day, make_week
from mmd.load import load_day, price_at, price_before
from mmd.stats import average_bps, shrink

CFG = config.load()
DONE = {"summary": "I looked around.", "worth_noticing": "", "next_time": "Look again."}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A temporary home, so tests never touch real recordings or brains."""
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "RAW", tmp_path / "raw")
    monkeypatch.setattr(config, "STATE", tmp_path / "state")
    return tmp_path


@pytest.fixture(scope="module")
def week():
    return make_week(5, Problem("fast markets", "picked_off", MAKERS[1], {"speed": "fast"}, 0.6))


@pytest.fixture(scope="module")
def fills(week):
    return exam.prepare(week, CFG)


# --- the profit split -------------------------------------------------------------------

def test_the_worked_example():
    """Fair price 100, buy at 99.95, 99.85 a minute later, 99.65 at the end: +5c, -15c, -20c."""
    prices = pd.DataFrame({"t": [0, 61_000, 500_000], "mid": [100.0, 99.85, 99.65]})
    fills = pd.DataFrame({"t": [1_000], "s": [1], "px": [99.95], "sz": [1.0]})
    r = split.split(fills, prices).iloc[0]
    assert [round(r[k], 2) for k in ("spread", "picked_off", "inventory", "total")] == [0.05, -0.15, -0.20, -0.30]


def test_every_cent_is_in_exactly_one_place(week):
    f = split.split(split.maker_fills(week[0]), week[0].bbo)
    assert np.allclose(f.spread + f.picked_off + f.inventory, f.total, atol=1e-6)


def test_total_matches_cash_plus_position(week):
    """A second way to get the same answer: follow one maker's cash and position to the end."""
    f = split.split(split.maker_fills(week[0]), week[0].bbo)
    f = f[f.maker == MAKERS[0]]
    cash, position = -(f.s * f.px * f.sz).sum(), (f.s * f.sz).sum()
    assert f.total.sum() == pytest.approx(cash + position * week[0].bbo.mid.iloc[-1], abs=1e-3)


def test_maker_is_the_one_who_was_waiting():
    trades = pd.DataFrame({"t": [1, 2], "side": ["B", "A"], "px": [1, 1], "sz": [1, 1], "buyer": ["b", "b"], "seller": ["s", "s"]})
    f = split.maker_fills(SimpleNamespace(trades=trades))
    assert list(f.maker) == ["s", "b"] and list(f.s) == [-1, 1]


def test_price_before_never_peeks():
    p = pd.DataFrame({"t": [10, 20], "mid": [1.0, 2.0]})
    assert price_before(p, [20])[0] == 1.0 and price_at(p, [20])[0] == 2.0 and np.isnan(price_before(p, [10])[0])


def test_trades_near_a_gap_are_dropped():
    f = pd.DataFrame({"t": [0, 100_000, 300_000]})
    kept, lost = split.drop_gaps(f, pd.DataFrame({"feed": ["bbo"], "start": [120_000], "end": [130_000]}))
    assert list(kept.t) == [0, 300_000] and lost == pytest.approx(1 / 3)


# --- the sceptic ------------------------------------------------------------------------

def test_finds_the_planted_problem_and_ignores_the_innocent(fills):
    assert excess(fills, MAKERS[1], {"speed": "fast"}, "picked_off")["z"] < -4
    assert abs(excess(fills, MAKERS[0], {"size": "large"}, "spread")["z"]) < 3.5


def test_verdicts(fills):
    case = {"maker": MAKERS[1], "condition": {"speed": "fast"}, "metric": "picked_off", "direction": "worse"}
    assert judge(fills, case, .01, 200)[0] == "proven"
    assert judge(fills, case | {"direction": "better"}, .01, 200)[0] == "failed"
    assert judge(fills, case | {"maker": "Maker Z"}, .01, 200)[0] == "not enough data"


def test_a_burst_of_trades_is_not_lots_of_evidence():
    t = np.repeat(np.arange(20) * 300_000, 50)
    money = np.repeat(np.random.default_rng(0).normal(0, 1, 20), 50)
    _, se = average_bps(money, np.ones(1000), t)
    assert se > 5 * money.std() / np.sqrt(1000) * 1e4


def test_too_little_evidence_is_cant_tell_not_no_difference():
    from mmd.evidence import fair_z
    assert fair_z(1.0, np.array([1.0, 1.0])) is None                  # two pieces: we can't tell
    assert fair_z(1.0, np.zeros(5)) is None
    assert fair_z(1.0, np.ones(20)) > 0
    assert diary.strength(None) == "not enough independent data to test" and diary.strength(0.0) == "no more than noise"
    two_bursts = pd.DataFrame({"t": np.repeat([0, 900_000], 200), "maker": np.tile(["a", "b"], 200), "notional": 1.0,
                               "picked_off": np.random.default_rng(1).normal(0, 1, 400), **{c: "x" for c in makers.CONDITIONS}})
    r = excess(two_bursts, "a", {}, "picked_off")
    assert r["z"] is None and r["fewest_fills"] == 200
    case = {"maker": "a", "condition": {}, "metric": "picked_off", "direction": "worse"}
    assert judge(two_bursts, case, .01, 100)[0] == "not enough data"


def test_little_evidence_is_pulled_to_the_group():
    out = shrink([-1, 0, 1, 10], [.1, .1, .1, 20])
    assert abs(out[3]) < 5 and abs(out[0] + 1) < .1


# --- the team ---------------------------------------------------------------------------

def test_no_two_agents_share_a_job():
    team.check_no_overlap()
    with pytest.raises(ValueError):
        team.check_no_overlap({"a": {"owns": "spread"}, "b": {"owns": "spread"}})


def test_an_agent_cannot_see_another_agents_number(fills, home):
    box = ai.Investigator("spread", fills, "2000-01-07", Brain("spread"))
    assert "picked_off" not in box.fills and "inventory" not in box.fills and "total" not in box.fills
    assert "spread" not in ai.Investigator("picked_off", fills, "2000-01-07", Brain("picked_off")).fills


def test_long_notes_are_kept_and_a_cut_is_marked(home):
    b = Brain("spread")
    b.add_note("2030-01-01", "x" * 600)
    b.add_note("2030-01-02", "y" * 5000)
    assert b.data["notes"][0]["text"] == "x" * 600
    assert len(b.data["notes"][1]["text"]) == 1000 and b.data["notes"][1]["text"].endswith("…")


def test_each_agent_has_its_own_brain(home):
    a = Brain("spread"); a.add_note("d", "mine"); a.save()
    assert Brain("picked_off").data["notes"] == [] and Brain("spread").data["notes"][0]["text"] == "mine"


def test_the_same_claim_cannot_be_made_twice(fills, home):
    claim = dict(maker=MAKERS[1], condition={"speed": "fast"}, direction="worse", confidence=.8, claim="x")
    box = ai.Investigator("picked_off", fills, "d", Brain("picked_off"))
    assert "Recorded" in box.make_claim(**claim) and "already waiting" in box.make_claim(**claim)


def test_agent_loop_survives_mistakes_and_stops(fills, home):
    script = [("breakdown", {"by": "nonsense"}), ("delete_everything", {}),
              ("make_claim", dict(maker=MAKERS[1], condition={"speed": "fast"}, direction="worse", confidence=2, claim="Maker B is slow")),
              ("finish", DONE)]
    cfg = CFG | {"ai": CFG["ai"] | {"monthly_budget_usd": 1e9}}
    claims, log, _ = ai.investigate("picked_off", fills, "d", ScriptedAI(script), cfg)
    assert len(log) == 4 and claims[0]["confidence"] == 0.99 and "No tool" in log[1]["answer"]


def test_agents_stop_at_the_budget(fills, home):
    cfg = CFG | {"ai": CFG["ai"] | {"monthly_budget_usd": 0.002}}
    pretend = ScriptedAI([("breakdown", {"by": "hour"})] * 50)
    _, log, _ = ai.investigate("picked_off", fills, "d", pretend, cfg)
    assert log[-1] == {"stopped": "monthly budget reached"} and len(pretend.seen) == 2      # each call costs $0.00115


# --- our own market maker ---------------------------------------------------------------

def test_paper_profit_equals_cash_plus_position(week):
    r = paper.trade_day(week[0], CFG)
    assert r["trades"] > 100 and np.isfinite(r["profit"]).all()


def test_staying_out_means_fewer_trades_and_bad_rules_are_refused(week):
    r = paper.compare_rule(week[:2], CFG, {"condition": {"speed": "fast"}, "action": "stay_out"})
    assert r["with_rule"]["trades"] < r["without"]["trades"]
    with pytest.raises(ValueError):
        paper.check_rule({"condition": {"size": "large"}, "action": "stay_out"})     # nobody can know the size first


def test_coach_needs_a_proven_lesson(week, home):
    box = coach.Coach(week[:1], [], "d", Brain("coach"), CFG)
    with pytest.raises(ValueError):
        box.try_rule(lesson="made-up", condition={"speed": "fast"}, action="stay_out")


# --- recording, nights and publishing ---------------------------------------------------

def test_recorder_saves_what_the_exchanges_send(tmp_path):
    """Two pretend exchanges send messages in the documented format."""
    async def hyperliquid(ws):
        assert json.loads(await ws.recv())["subscription"]["type"] == "trades"
        await ws.recv()
        await ws.send(json.dumps({"channel": "subscriptionResponse", "data": {}}))
        await ws.send(json.dumps({"channel": "bbo", "data": {"coin": "BTC", "time": 1_700_000_000_000, "bbo": [{"px": "99", "sz": "1", "n": 1}, {"px": "101", "sz": "1", "n": 1}]}}))
        await ws.send(json.dumps({"channel": "trades", "data": [{"coin": "BTC", "side": "B", "px": "101", "sz": "2", "hash": "0x", "time": 1_700_000_000_500, "tid": 7, "users": ["0xb", "0xs"]}]}))
        await asyncio.sleep(5)

    async def binance(ws):
        for i in range(10):
            await ws.send(json.dumps({"e": "bookTicker", "b": "99.5", "a": "100.5", "T": 1_700_000_000_000 + i * 20, "E": 1}))
        await asyncio.sleep(5)

    async def go():
        async with websockets.serve(hyperliquid, "127.0.0.1", 0) as a, websockets.serve(binance, "127.0.0.1", 0) as b:
            urls = {n: f"ws://127.0.0.1:{s.sockets[0].getsockname()[1]}" for n, s in (("hyperliquid", a), ("binance", b))}
            await recorder.record(tmp_path, CFG, seconds=2, urls=urls)
    asyncio.run(go())
    day = load_day("2023-11-14", tmp_path)
    assert day.trades.seller[0] == "0xs" and day.bbo.mid[0] == 100 and len(day.binance) == 2      # 10 a second at most


def test_switching_off_and_on_again_is_a_gap(tmp_path):
    """Otherwise trades just before the break would be judged on an old price."""
    import time
    now = int(time.time() * 1000)
    before = recorder.Writer(tmp_path)
    before.write("binance", now - 60_000, (now - 60_000, "1", "2"))
    before.flush()
    assert recorder.last_recorded(tmp_path, ["binance"]) == now - 60_000 and recorder.last_recorded(tmp_path, ["trades"]) is None

    async def binance(ws):
        await ws.send(json.dumps({"b": "1", "a": "2", "T": int(time.time() * 1000)}))
        await asyncio.sleep(5)

    async def go():
        async with websockets.serve(binance, "127.0.0.1", 0) as server:
            url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            await recorder.record(tmp_path, CFG, seconds=1.5, urls={"hyperliquid": url, "binance": url})
    asyncio.run(go())
    gaps = pd.concat(map(pd.read_csv, tmp_path.glob("*/gaps.csv")))
    assert (gaps.feed == "binance").all() and gaps.start.min() == now - 60_000 and gaps.end.max() >= now


def test_look_agrees_with_the_real_rule_and_checks_everyone(week):
    """Twenty huge one-off traders must not push the real market makers off the list."""
    day = week[0]
    noise = pd.DataFrame({"t": day.trades.t.iloc[100:120].to_numpy(), "side": "B", "px": day.trades.px.iloc[100:120].to_numpy(), "sz": 5000.0,
                          "buyer": "0xbuyer", "seller": [f"0xwhale{i}" for i in range(20)], "tid": range(10**6, 10**6 + 20)})
    busy = SimpleNamespace(trades=pd.concat([day.trades, noise]).sort_values("t", ignore_index=True), bbo=day.bbo)
    table, hours, trades, needed = look.look(busy, CFG)
    found = set(table.index[table.stopped_by.str.len() == 0])
    f = split.split(split.maker_fills(busy), busy.bbo)
    assert len(found) == 6 and found == set(makers.find_makers(f, CFG["makers"] | {"min_fills": needed}).index)


def test_a_maker_once_chosen_never_freezes(home):
    """Day 1 picks the 4 biggest. Day 2 only has room for 1 newcomer, but the other 3 must still
    get day 2's fills, or the 7-day table would show their day-1 numbers as if they were current."""
    for i, d in enumerate(["2030-01-01", "2030-01-02"]):
        save_as_recording(make_day([7, i], date=d), config.RAW)
    nightly.process_day("2030-01-01", CFG | {"makers": CFG["makers"] | {"max_makers": 4}})
    first = set(pd.read_pickle(nightly.fills_path("2030-01-01")).maker)
    note = nightly.process_day("2030-01-02", CFG | {"makers": CFG["makers"] | {"max_makers": 1}})
    second = set(pd.read_pickle(nightly.fills_path("2030-01-02")).maker)
    assert len(first) == 4 and first <= second
    assert note["makers"] == len(second) and note["passed_today"] == 1 and note["kept_from_before"] == len(second) - 1
    # The same choice is made when the exam prepares its days.
    week = [load_day(d) for d in ["2030-01-01", "2030-01-02"]]
    small = CFG | {"makers": CFG["makers"] | {"max_makers": 1}}
    assert exam.prepare(week, small).maker.nunique() >= 1
    known, _ = makers.choose(pd.DataFrame({"maker": ["new", "old"], "taker": "t", "s": [1, -1], "notional": 1.0, "sz": 1.0, "t": [0, 1]}),
                             CFG["makers"], ["old", "gone"])
    assert known == ["old"]                                  # kept because it traded; "gone" didn't trade


def test_half_written_lines_are_skipped(tmp_path):
    save_as_recording(make_day(1, date="2030-01-01"), tmp_path)
    whole = load_day("2030-01-01", tmp_path)
    for feed, half in (("trades", "1893499200000,B,10"), ("bbo", "1893499200000,99999.5,99"), ("binance", "18934")):
        with open(tmp_path / "2030-01-01" / f"{feed}-08.csv", "a") as f:
            f.write(half)
    writer = recorder.Writer(tmp_path)                                         # and then the recorder starts again
    writer.write("bbo", 1893484800000, (1893484800000, "1", "2"))
    writer.flush()
    again = load_day("2030-01-01", tmp_path)
    assert len(again.trades) == len(whole.trades) and len(again.binance) == len(whole.binance) and len(again.bbo) == len(whole.bbo) + 1


def test_connections_are_always_verified():
    context = recorder.secure(recorder.HYPERLIQUID)
    assert context.verify_mode.name == "CERT_REQUIRED" and context.check_hostname and len(context.get_ca_certs()) > 50


def test_a_gap_over_midnight_is_written_on_both_days(tmp_path):
    recorder.Writer(tmp_path).gap("binance", 86_400_000 - 1000, 86_400_000 + 1000)
    assert (tmp_path / "1970-01-01" / "gaps.csv").exists() and (tmp_path / "1970-01-02" / "gaps.csv").exists()


def test_two_weeks_of_nights(home):
    """A claim made in week one is tested on week two, proven, and then unlocks the coach."""
    problem = Problem("fast markets", "picked_off", MAKERS[1], {"speed": "fast"}, 0.9)
    dates = pd.date_range("2030-01-01", periods=14).strftime("%Y-%m-%d")
    for i, d in enumerate(dates):
        save_as_recording(make_day([3, i], problem, date=d, style=3), config.RAW)
    cfg = CFG | {"ai": CFG["ai"] | {"monthly_budget_usd": 1e9}}
    for d in dates[:7]:
        nightly.process_day(d, cfg)
    quiet = [("finish", DONE)]
    report = nightly.run_agents(dates[6], cfg, ScriptedAI(quiet + [
        ("make_claim", dict(maker="Maker B", condition={"speed": "fast"}, direction="worse", confidence=.9, claim="Maker B suffers in fast markets")),
        ("finish", DONE)]))
    assert report["picked_off"]["claims"] == ["picked_off-001"] and "waiting" in report["coach"]
    for d in dates[7:13]:
        nightly.process_day(d, cfg)
        assert nightly.judge_claims(d, cfg) == []                # too early
    nightly.process_day(dates[13], cfg)
    verdict, = nightly.judge_claims(dates[13], cfg)
    assert verdict["status"] == "proven"
    report = nightly.run_agents(dates[13], cfg, ScriptedAI(quiet * 2 + [
        ("submit_rule", dict(lesson="picked_off-001", condition={"speed": "fast"}, action="widen", times=2, claim="Widen", confidence=.7)),
        ("finish", DONE)]))
    assert "error" not in report["coach"] and Brain("coach").cases("waiting")[0]["rule"]["times"] == 2
    read = lambda name: "\n".join(p.text for p in Document(diary.build(name)).paragraphs)
    picked = read("picked_off")
    assert "Proven: “Maker B suffers in fast markets”" in picked and "Claimed: Maker B suffers" in picked
    assert picked.index("14 January 2030") < picked.index("7 January 2030")             # newest first
    assert "Maker B suffers" not in read("spread") and "Still switched off" in read("coach") and "2 times wider" in read("coach")
    page = nightly.results(dates[13], cfg)
    assert page["score"] == {"tested": 1, "proven": 1, "expected_by_luck": 0.01} and not page["example"]
    json.dumps(page, allow_nan=False)

    # The dashboard: the newest day hour by hour, and what each agent did that night.
    day = page["day"]
    assert day["date"] == dates[13] and "All market makers" in day["makers"]
    f = pd.read_pickle(nightly.fills_path(dates[13]))
    for name, rows in day["makers"].items():
        assert [r["hour"] for r in rows] == nightly.HOURS
        mine = f if name == "All market makers" else f[f.maker == name]
        assert sum(r["fills"] for r in rows) == len(mine)
        assert sum(r["spread"] + r["picked_off"] for r in rows) == pytest.approx(mine.spread.sum() + mine.picked_off.sum(), abs=0.5)
    night = page["overnight"]
    assert set(night) == set(team.TEAM) and night["picked_off"]["status"] == night["coach"]["status"] == "ran"
    assert night["picked_off"]["claims_tested"] == ["picked_off-001"] and night["coach"]["claims_made"] == ["coach-001"]
    assert night["coach"]["tools"][-1] == "finish" and night["coach"]["finished"]


def test_the_dashboard_never_shows_errors_or_made_up_data(home):
    save_as_recording(make_day(1, date="2030-01-01"), config.RAW)
    nightly.process_day("2030-01-01", CFG)
    nightly.run_agents("2030-01-01", CFG, ScriptedAI([]))          # the pretend AI fails at once
    night = nightly.results("2030-01-01", CFG)["overnight"]
    assert night["spread"]["status"] == "broke" and night["coach"]["status"] == "switched off"
    assert "Traceback" not in json.dumps(night) and "Traceback" in nightly.night_path("2030-01-01").read_text()
    page = (config.DOCS / "dashboard.html").read_text()
    assert "No real data yet" in page and "r.example" in page               # an example file is refused, not drawn
    page = (config.DOCS / "agents3d.html").read_text()
    assert "No real data yet" in page and "r.example" in page
    assert re.findall(r"fetch\((.*?),", page) == ["'data/results.json'"]     # it reads one file, and sends nothing
    assert not re.search(r"POST|XMLHttpRequest|WebSocket|sendBeacon", page)
    # The made-up preview only appears when asked for in the address, and always under a "not real" banner.
    assert "const r=SAMPLE?MADE_UP:await fetch(" in page and "Sample data · not real" in page and "not live" in page
    for html in config.DOCS.glob("*.html"):                                 # no server address on the public page
        assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", html.read_text()), html.name


def test_a_broken_agent_still_gets_a_diary(home):
    save_as_recording(make_day(1, date="2030-01-01"), config.RAW)
    nightly.process_day("2030-01-01", CFG)
    report = nightly.run_agents("2030-01-01", CFG, ScriptedAI([]))          # the pretend AI fails at once
    assert "error" in report["spread"] and "error" in report["picked_off"]
    assert "Something broke tonight" in "\n".join(p.text for p in Document(diary.build("spread")).paragraphs)


def test_a_rule_reads_the_same_however_the_number_was_typed():
    rule = {"condition": {"speed": "fast"}, "action": "widen"}
    assert diary.rule_words(rule | {"times": 2}) == diary.rule_words(rule | {"times": 2.0}) == "quote 2 times wider when the market is moving fast"


def test_odd_characters_do_not_break_word(home):
    diary.add_day("spread", "2030-01-01", [{"tool": "finish", "asked": {"summary": "a\x00b\x0bc"}, "answer": ""}])
    assert "abc" in "\n".join(p.text for p in Document(diary.build("spread")).paragraphs)


def test_nothing_is_public_until_it_is_approved(home, monkeypatch):
    """Two local repos stand in for GitHub. We play the part of the person pressing Merge."""
    run = lambda *a, cwd=home: subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
    me = ["-c", "user.name=x", "-c", "user.email=x@x"]
    for name in ("public", "private"):
        run("git", "init", "-q", "--bare", "-b", "main", str(home / f"{name}.git"))
        run("git", "clone", "-q", str(home / f"{name}.git"), str(home / f"seed-{name}"))
        (home / f"seed-{name}" / "README.md").write_text("hi")
        for a in (["checkout", "-q", "-B", "main"], ["add", "."], [*me, "commit", "-qm", "first"], ["push", "-q", "origin", "main"]):
            run("git", *a, cwd=home / f"seed-{name}")
    state = {"private": True, "open": [], "closed": [], "calls": []}

    def pretend(method, repo, path, **body):
        state["calls"].append((method, repo, path))
        if path == "":
            return {"private": state["private"]}
        if method == "GET":
            return state[body["state"]]
        if method == "POST":
            state["open"] = [{"number": 1, "html_url": "u", "title": body["title"]}]
        return {"html_url": "u"}
    monkeypatch.setattr(publish, "github", pretend)
    monkeypatch.setattr(publish, "address", lambda repo: str(home / f"{repo.split('/')[1]}.git"))
    for k, v in {"GITHUB_REPO": "me/public", "GITHUB_PRIVATE_REPO": "me/private", "GITHUB_TOKEN": "secret"}.items():
        monkeypatch.setenv(k, v)
    head = lambda repo, branch="main": run("git", "rev-parse", branch, cwd=home / f"{repo}.git")
    show = lambda repo, file: run("git", "show", f"main:{file}", cwd=home / f"{repo}.git")
    before = head("public")

    diary.add_day("spread", "2030-01-01", [], problem="hello")
    diary.build("spread")
    out = config.STATE / "outbox" / "results.json"
    out.parent.mkdir(parents=True)
    for date in ("2030-01-01", "2030-01-02"):
        out.write_text(json.dumps({"coin": "BTC", "up_to": date, "days": 1, "makers": [], "cases": []}))
        publish.save_diaries(date)
        assert publish.ask_for_approval(date) == "u"
    assert "Spread-agent-diary.docx" in run("git", "ls-tree", "-r", "--name-only", "main", cwd=home / "private.git")
    assert publish.release() == "nothing approved since last time" and head("public") == before
    assert {repo for m, repo, _ in state["calls"] if m != "GET"} == {"me/private"}

    run("git", "fetch", "-q", cwd=home / "seed-private")                     # now we press Merge
    run("git", "reset", "-q", "--hard", "origin/main", cwd=home / "seed-private")
    run("git", *me, "merge", "-q", "--no-ff", "-m", "yes", "origin/nightly", cwd=home / "seed-private")
    run("git", "push", "-q", "origin", "main", cwd=home / "seed-private")
    state["open"], state["closed"] = [], [
        {"merged_at": None, "merge_commit_sha": "nope", "title": "One we said no to"},
        {"merged_at": "2030-01-02T09:00:00Z", "merge_commit_sha": head("private"), "title": "Results up to 2030-01-02"}]
    out.write_text(json.dumps({"coin": "BTC", "up_to": "2030-01-03", "days": 1, "makers": [], "cases": []}))
    publish.ask_for_approval("2030-01-03")                                   # a newer night is waiting, not approved
    assert publish.release() == "published: Results up to 2030-01-02"
    assert json.loads(show("public", "docs/data/results.json"))["up_to"] == "2030-01-02"
    assert "diaries" not in run("git", "ls-tree", "-r", "--name-only", "main", cwd=home / "public.git")
    assert publish.release() == "nothing approved since last time"

    state["private"] = False
    with pytest.raises(RuntimeError, match="is public"):
        publish.save_diaries("2030-01-04")
    assert publish.hide("x secret x") == "x *** x"
