"""One brain per agent: its claims, how they turned out, and its own short notes.

An agent is shown its own brain and nobody else's. The one exception is the coach, which is
also given the list of proven lessons, because turning those into rules is its job."""
import json

from . import config

MAX_NOTES = 15
MAX_NOTE_CHARS = 1000      # long enough for a real thought; 15 of them still fit easily in a night's prompt


class Brain:
    def __init__(self, name, folder=None):
        self.name = name
        self.path = (folder or config.STATE / "brains") / f"{name}.json"
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {"cases": [], "notes": []}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=1))

    def add_case(self, date, claim):
        case = {"id": f"{self.name}-{len(self.data['cases']) + 1:03d}", "made_on": date, "status": "waiting", **claim}
        self.data["cases"].append(case)
        return case

    def add_note(self, date, text):
        if len(text) > MAX_NOTE_CHARS:
            text = text[:MAX_NOTE_CHARS - 1] + "…"           # the mark shows it was cut, so nobody reads half a note as whole
        self.data["notes"] = (self.data["notes"] + [{"date": date, "text": text}])[-MAX_NOTES:]

    def cases(self, status=None):
        return [c for c in self.data["cases"] if status is None or c["status"] == status]

    def how_sure_vs_how_right(self):
        """Compares the agent's stated confidence with how often it was actually right."""
        done = [c for c in self.data["cases"] if c["status"] in ("proven", "failed")]
        if not done:
            return None
        return {"claims_tested": len(done),
                "average_confidence": round(sum(c["confidence"] for c in done) / len(done), 2),
                "actually_right": round(sum(c["status"] == "proven" for c in done) / len(done), 2)}

    def as_text(self, latest=25):
        """What the agent reads at the start of each night."""
        lines = []
        score = self.how_sure_vs_how_right()
        if score:
            lines.append(f"Your record: {score['claims_tested']} claims tested. You said you were "
                         f"{score['average_confidence']:.0%} sure on average and were right {score['actually_right']:.0%} of the time.")
        for c in self.data["cases"][-latest:]:
            lines.append(f"- [{c['status']}] {c['id']} ({c['made_on']}): {c['claim']}")
        lines += [f"- Your note ({n['date']}): {n['text']}" for n in self.data["notes"]]
        return "\n".join(lines) or "Empty. This is your first night."
