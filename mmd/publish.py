"""Asks for your approval on GitHub. It can ask, but it has no code that can say yes.

Every night it puts the new results on a side branch called 'nightly' and opens a pull request.
You read it and press Merge (the GitHub phone app works). Only then does the public page change.
Until you do, each new night is added to the same request.

Needs two settings on the server: GITHUB_REPO (like yourname/market-making-detective) and GITHUB_TOKEN."""
import json
import os
import shutil
import subprocess

import requests

from . import config
from .team import TEAM

WORK = config.ROOT / "publish"      # a separate copy of the repo, so the running code is never touched
BRANCH = "nightly"


def git(*args, where=None):
    done = subprocess.run(["git", *args], cwd=where or WORK, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(hide(f"git {args[0]} failed: {done.stderr.strip()}"))
    return done.stdout.strip()


def hide(text):
    """Keeps the token out of error messages and logs."""
    token = os.environ.get("GITHUB_TOKEN")
    return text.replace(token, "***") if token else text


def github(method, path, **body):
    reply = requests.request(method, f"https://api.github.com/repos/{os.environ['GITHUB_REPO']}{path}", timeout=30,
                             headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                                      "Accept": "application/vnd.github+json"},
                             **({"json": body} if method != "GET" else {"params": body}))
    reply.raise_for_status()
    return reply.json()


def summary(r):
    new = [c for c in r["cases"] if c["made_on"] == r["up_to"]]
    tested = [c for c in r["cases"] if c["tested_on"] == r["up_to"]]
    lines = [f"**{r['coin']}, up to {r['up_to']}** ({r['days']} days, {len(r['makers'])} market makers)", "",
             "**New claims**", *([f"- {c['agent']}: {c['claim']} ({c['confidence']:.0%} sure)" for c in new] or ["- none"]), "",
             "**Tested today**", *([f"- {c['status']}: {c['claim']}" for c in tested] or ["- none"]), "",
             "Press **Merge** to make this public. Close it to say no."]
    return "\n".join(lines)


def ask_for_approval(date):
    repo, token = os.environ["GITHUB_REPO"], os.environ["GITHUB_TOKEN"]
    url = os.environ.get("GITHUB_URL", f"https://x-access-token:{token}@github.com/{repo}.git")
    if not WORK.exists():
        git("clone", "-q", url, str(WORK), where=config.ROOT)
        git("config", "user.name", "Market Making Detective")
        git("config", "user.email", "detective@users.noreply.github.com")
    git("fetch", "-q", "--prune", "origin")
    waiting = github("GET", "/pulls", state="open", head=f"{repo.split('/')[0]}:{BRANCH}")
    git("checkout", "-q", "-B", BRANCH, f"origin/{BRANCH}" if waiting else "origin/main")

    results = json.loads((config.STATE / "outbox" / "results.json").read_text())
    data = WORK / "docs" / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "results.json").write_text(json.dumps(results, indent=1))
    for name in TEAM:                                    # a public copy of each brain, so dates can be checked
        brain = config.STATE / "brains" / f"{name}.json"
        if brain.exists():
            (data / "brains").mkdir(exist_ok=True)
            shutil.copy(brain, data / "brains" / f"{name}.json")
    git("add", "docs/data")
    if not git("status", "--porcelain"):
        return "nothing new"
    git("commit", "-q", "-m", f"Results up to {date}")
    git("push", "-q", "--force", "origin", BRANCH)       # only ever this side branch, never main
    if waiting:
        github("PATCH", f"/pulls/{waiting[0]['number']}", title=f"Results up to {date}", body=summary(results))
        return waiting[0]["html_url"]
    return github("POST", "/pulls", title=f"Results up to {date}", head=BRANCH, base="main", body=summary(results))["html_url"]
