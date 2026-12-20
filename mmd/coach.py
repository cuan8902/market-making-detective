"""The coach's tools. It starts only after a lesson has been proven."""
import json

from . import ai, paper
from .brain import Brain

RULE = {"lesson": {"type": "string", "description": "id of the proven lesson behind the rule"},
        "condition": {"type": "object", "description": "One of binance, speed or hour, e.g. {\"speed\": \"fast\"}"},
        "action": {"type": "string", "enum": ["widen", "stay_out"]},
        "times": {"type": "number", "description": "Only for widen: 1.2 to 5"}}

TOOLS = [
    {"name": "try_rule", "description": "Runs our paper market maker on past days with and without a rule.",
     "input_schema": {"type": "object", "properties": RULE, "required": ["lesson", "condition", "action"]}},
    {"name": "submit_rule", "description": "Sends one rule to be tested on the next 7 days.",
     "input_schema": {"type": "object", "properties": {**RULE, "claim": {"type": "string"}, "confidence": {"type": "number"}},
                      "required": ["lesson", "condition", "action", "claim", "confidence"]}},
    *[t for t in ai.INVESTIGATOR_TOOLS if t["name"] in ("save_note", "finish")],
]


class Coach:
    def __init__(self, days, lessons, date, brain, cfg):
        self.days, self.lessons, self.date, self.brain, self.cfg = days, {c["id"]: c for c in lessons}, date, brain, cfg
        self.done, self.sent = False, 0

    def _rule(self, lesson, condition, action, times=None):
        if lesson not in self.lessons:
            raise ValueError("That is not a proven lesson")
        rule = {"condition": condition, "action": action}
        return rule | ({"times": float(times)} if action == "widen" and times else {})

    def try_rule(self, **asked):
        return paper.compare_rule(self.days, self.cfg, self._rule(**asked))

    def submit_rule(self, claim, confidence, **asked):
        if self.sent:
            return "Refused: one rule a night."
        rule = self._rule(**asked)
        paper.check_rule(rule)
        if any(c["rule"] == rule for c in self.brain.cases("waiting")):
            return "Refused: this rule is already waiting to be tested."
        self.sent = 1
        case = self.brain.add_case(self.date, {"rule": rule, "lesson": asked["lesson"], "claim": claim[:300],
                                               "confidence": min(max(float(confidence), 0.5), 0.99)})
        return f"Recorded as {case['id']}."

    def save_note(self, text):
        self.brain.add_note(self.date, text)
        return "saved"

    def finish(self, summary, worth_noticing="", next_time=""):
        self.done = True
        return "Good night."


def coach(days, lessons, date, client, cfg):
    brain = Brain("coach")
    box = Coach(days, lessons, date, brain, cfg)
    listed = [{k: c[k] for k in ("id", "claim", "condition", "direction")} for c in lessons]
    opening = f"Date: {date}\n\nYOUR BRAIN\n{brain.as_text()}\n\nPROVEN LESSONS\n{json.dumps(listed, indent=1)}"
    return ai.run("coach", box, TOOLS, opening, client, cfg), brain
