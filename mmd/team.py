"""Who is on the team, what each one owns, and the check that no two overlap."""
from . import config

TEAM = {
    "spread":     {"owns": "spread",     "job": "How much each market maker earns for quoting, and where they quote too tight."},
    "picked_off": {"owns": "picked_off", "job": "Who loses money in the first 60 seconds after a trade, and why."},
    "coach":      {"owns": "rules",      "job": "Turns proven lessons into rules for our own paper market maker."},
}


def check_no_overlap(team=TEAM):
    """Stops everything if two agents own the same thing, or if instructions are missing."""
    owned = [a["owns"] for a in team.values()]
    doubles = {x for x in owned if owned.count(x) > 1}
    if doubles:
        raise ValueError(f"Two agents own the same job: {', '.join(sorted(doubles))}")
    for name in team:
        if not (config.AGENTS / name / "INSTRUCTIONS.md").exists():
            raise ValueError(f"{name} has no INSTRUCTIONS.md")


def instructions(name):
    shared = (config.AGENTS / "SHARED_RULES.md").read_text()
    return (config.AGENTS / name / "INSTRUCTIONS.md").read_text() + "\n\n" + shared
