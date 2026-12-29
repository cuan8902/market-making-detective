"""Runs one AI agent for one night.

The agent works in a loop: it picks a tool, we run it, it reads the answer and picks again,
until it makes its claims or finishes. It decides what to look at. It cannot see another agent's
money column, change code, or spend past the budget, because none of those is a tool it has."""
import json
from datetime import datetime, timezone

from . import config, stats
from .brain import Brain
from .evidence import excess, key
from .makers import CONDITIONS
from .team import TEAM, instructions

# dollars per million tokens (input, output), from Anthropic's price list, Dec 2026
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0)}

CONDITION = {"type": "object", "description": "One or two conditions, e.g. {\"binance\": \"moved_against\"}. Empty means all fills.",
             "properties": {c: {"type": "string"} for c in CONDITIONS}, "additionalProperties": False}
GROUP = {"maker": {"type": "string"}, "condition": CONDITION}

INVESTIGATOR_TOOLS = [
    {"name": "breakdown", "description": "Your number, in bps, for each value of one condition. Leave maker out for all makers together.",
     "input_schema": {"type": "object", "properties": {"by": {"type": "string", "enum": ["maker", *CONDITIONS]},
                      "maker": {"type": "string"}}, "required": ["by"]}},
    {"name": "compare", "description": "The test that counts. 'excess_bps' is how much worse (below zero) this maker gets in this situation, beyond how much everyone else does. 'z' is null when there are too few separate 5-minute pieces to judge: that means 'can't tell', not 'no difference'.",
     "input_schema": {"type": "object", "properties": GROUP, "required": ["maker", "condition"]}},
    {"name": "save_note", "description": "Saves one note (up to 1,000 characters) to your own brain for future nights. You keep your 15 newest notes.",
     "input_schema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "make_claim", "description": "Makes a prediction that will be tested on the next 7 days. At most 2 a night.",
     "input_schema": {"type": "object", "properties": {**GROUP, "direction": {"type": "string", "enum": ["worse", "better"]},
                      "confidence": {"type": "number", "description": "0.5 to 0.99: the chance this is proven"},
                      "claim": {"type": "string", "description": "One plain-English sentence"}},
                      "required": ["maker", "condition", "direction", "confidence", "claim"]}},
    {"name": "finish", "description": "Ends the night and writes your diary. Finishing with no claim is fine when nothing stands out.",
     "input_schema": {"type": "object", "properties": {
         "summary": {"type": "string", "description": "3 to 6 sentences for a student who wasn't there: what you looked at, why, and what you concluded"},
         "worth_noticing": {"type": "string", "description": "Anything unusual or useful, even if unproven. Say so if unproven. Leave empty if nothing"},
         "next_time": {"type": "string", "description": "One sentence: what you'd look at next"}}, "required": ["summary", "worth_noticing", "next_time"]}},
]


class Investigator:
    """The tools for the spread and picked-off agents. Each can only see the metric it owns."""

    def __init__(self, name, fills, date, brain, taken=()):
        self.metric = TEAM[name]["owns"]
        keep = ["t", "maker", "notional", self.metric, *CONDITIONS]
        self.fills = fills[keep]             # everyone else's numbers are simply not there
        self.date, self.brain = date, brain
        self.taken = {key(c) for c in brain.cases("waiting")} | set(taken)
        self.claims, self.done = [], False

    def breakdown(self, by, maker=None):
        f = self.fills if maker is None else self.fills[self.fills.maker == maker]
        rows = {}
        for value, g in f.groupby(by, observed=True):
            if len(g) >= 30:
                mean, se = stats.average_bps(g[self.metric], g.notional, g.t)
                rows[value] = {"bps": round(mean, 3), "plus_minus": round(se, 3) if se < 1e9 else None,
                               "fills": len(g), "dollars": round(float(g[self.metric].sum()))}
        worst_first = sorted(rows.items(), key=lambda r: r[1]["bps"])
        return dict(worst_first[:25])

    def compare(self, maker, condition):
        return excess(self.fills, maker, condition, self.metric)

    def save_note(self, text):
        self.brain.add_note(self.date, text)
        return "saved"

    def make_claim(self, maker, condition, direction, confidence, claim):
        if len(self.claims) >= 2:
            return "Refused: two claims a night is the limit."
        seen = excess(self.fills, maker, condition, self.metric)
        if seen["fewest_fills"] < 100:
            return f"Refused: too few fills to test ({seen['fewest_fills']})."
        case = {"metric": self.metric, "maker": maker, "condition": condition, "direction": direction,
                "confidence": min(max(float(confidence), 0.5), 0.99), "claim": claim[:300], "seen": seen}
        if key(case) in self.taken:
            return "Refused: this claim is already waiting to be tested."
        self.taken.add(key(case))
        self.claims.append(self.brain.add_case(self.date, case))
        return f"Recorded as {self.claims[-1]['id']}. It will be tested on the next 7 days."

    def finish(self, summary, worth_noticing="", next_time=""):
        self.done = True
        return "Good night."


# --- money ------------------------------------------------------------------------------

def _spend_file():
    return config.STATE / "spending.json"


def spent_this_month():
    path = _spend_file()
    return json.loads(path.read_text()).get(f"{datetime.now(timezone.utc):%Y-%m}", 0.0) if path.exists() else 0.0


def add_spending(model, usage):
    """Adds the cost of one call. An unknown model raises an error rather than running for free."""
    into, out = PRICES[model]
    read = getattr(usage, "cache_read_input_tokens", 0) or 0
    wrote = getattr(usage, "cache_creation_input_tokens", 0) or 0
    prompt = usage.input_tokens + read + wrote
    if "haiku" in model and prompt > 100_000:
        into, out = into * 5, out * 5
    cost = (prompt * into + usage.output_tokens * out) / 1e6      # counts cached tokens at full price, so never too low
    path, month = _spend_file(), f"{datetime.now(timezone.utc):%Y-%m}"
    book = json.loads(path.read_text()) if path.exists() else {}
    book[month] = book.get(month, 0.0) + cost
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(book, indent=1))
    return cost


# --- the loop ---------------------------------------------------------------------------

def run(name, toolbox, tools, opening, client, cfg):
    """Runs the agent until it finishes, runs out of turns, or reaches the budget."""
    ai, log = cfg["ai"], []
    messages = [{"role": "user", "content": opening}]
    for _ in range(ai["max_turns"]):
        if spent_this_month() >= ai["monthly_budget_usd"]:
            log.append({"stopped": "monthly budget reached"})
            break
        reply = client.messages.create(model=ai["model"], max_tokens=8000, system=instructions(name),
                                       output_config={"effort": ai["effort"]}, tools=tools, messages=messages)
        add_spending(ai["model"], reply.usage)
        messages.append({"role": "assistant", "content": reply.content})
        calls = [b for b in reply.content if b.type == "tool_use"]
        if not calls:
            break
        answers = []
        for call in calls:
            try:
                if call.name not in {t["name"] for t in tools}:
                    raise ValueError(f"No tool called {call.name}")
                answer, bad = getattr(toolbox, call.name)(**call.input), False
            except Exception as problem:          # a bad request is the agent's to fix, not a crash
                answer, bad = f"{type(problem).__name__}: {problem}", True
            log.append({"tool": call.name, "asked": call.input, "answer": answer})
            answers.append({"type": "tool_result", "tool_use_id": call.id, "content": json.dumps(answer, default=str), "is_error": bad})
        messages.append({"role": "user", "content": answers})
        if toolbox.done:
            break
    return log


def investigate(name, fills, date, client, cfg, taken=(), brain=None):
    brain = brain or Brain(name)
    box = Investigator(name, fills, date, brain, taken)
    opening = (f"Date: {date}. You have fills from {fills.t.nunique():,} moments across {fills.maker.nunique()} market makers.\n\n"
               f"YOUR BRAIN\n{brain.as_text()}\n\n"
               f"YOUR NUMBER BY MARKET MAKER (worst first)\n{json.dumps(box.breakdown('maker'))}")
    log = run(name, box, INVESTIGATOR_TOOLS, opening, client, cfg)
    return box.claims, log, brain
