"""Reads config.toml and says where files live."""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"       # recordings (too big for GitHub)
STATE = ROOT / "state"            # the agents' live brains, spending, labels
AGENTS = ROOT / "agents"          # instructions
DOCS = ROOT / "docs"              # the public web page


def load():
    with open(ROOT / "config.toml", "rb") as f:
        return tomllib.load(f)
