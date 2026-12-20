"""Two repos, so that nothing is public until you say yes.

  PRIVATE repo (only you can see it)
    diaries/        the agents' Word diaries, updated every night
    for_approval/   last night's results, sent to you as a pull request

  PUBLIC repo (the one on your CV)
    docs/data/      changes only after you press Merge on that pull request

Every 15 minutes the server runs 'release', which looks for a request you have merged and copies
exactly that version to the public page. There is no code here that can press Merge.

Settings on the server: GITHUB_REPO, GITHUB_PRIVATE_REPO and GITHUB_TOKEN.

Run:  python -m mmd.publish        check for an approval now"""
import json
import os
import shutil
import subprocess

import requests

from . import config
from .team import TEAM

BRANCH = "nightly"


def setting(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is missing. Add it to /etc/detective.env")
    return value


def hide(text):
    """Keeps the token out of error messages and logs."""
    token = os.environ.get("GITHUB_TOKEN")
    return text.replace(token, "***") if token else text


def git(where, *args):
    done = subprocess.run(["git", *args], cwd=where, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(hide(f"git {args[0]} failed: {done.stderr.strip()}"))
    return done.stdout.strip()


def address(repo):
    return f"https://x-access-token:{setting('GITHUB_TOKEN')}@github.com/{repo}.git"


def copy_of(repo):
    """A fresh working copy, kept apart from the running code."""
    where = config.ROOT / "publish" / repo.split("/")[1]
    if not where.exists():
        where.parent.mkdir(exist_ok=True)
        git(where.parent, "clone", "-q", address(repo), str(where))
        git(where, "config", "user.name", "Market Making Detective")
        git(where, "config", "user.email", "detective@users.noreply.github.com")
    git(where, "fetch", "-q", "--prune", "origin")
    return where


def github(method, repo, path, **body):
    reply = requests.request(method, f"https://api.github.com/repos/{repo}{path}", timeout=30,
                             headers={"Authorization": f"Bearer {setting('GITHUB_TOKEN')}", "Accept": "application/vnd.github+json"},
                             **({"json": body} if method != "GET" else {"params": body}))
    reply.raise_for_status()
    return reply.json()


def private_repo():
    """Refuses to go on if the 'private' repo is in fact public."""
    repo = setting("GITHUB_PRIVATE_REPO")
    if not github("GET", repo, "").get("private"):
        raise RuntimeError(f"{repo} is public. Make it private before anything is saved there.")
    return repo


def commit(where, folder, message):
    git(where, "add", "-A", folder)
    if not git(where, "status", "--porcelain", "--", folder):
        return False
    git(where, "commit", "-q", "-m", message)
    return True


def save_diaries(date):
    """Puts the Word diaries in the private repo. No approval needed, because only you can see them."""
    where = copy_of(private_repo())
    git(where, "checkout", "-q", "-B", "main", "origin/main")
    (where / "diaries").mkdir(exist_ok=True)
    for doc in (config.STATE / "diary").glob("*-diary.docx"):
        shutil.copy(doc, where / "diaries" / doc.name)
    if commit(where, "diaries", f"Diaries for {date}"):
        git(where, "push", "-q", "origin", "main")
        return "saved"
    return "nothing new"


def summary(r):
    new = [c for c in r["cases"] if c["made_on"] == r["up_to"]]
    tested = [c for c in r["cases"] if c["tested_on"] == r["up_to"]]
    return "\n".join([f"**{r['coin']}, up to {r['up_to']}** ({r['days']} days, {len(r['makers'])} market makers)", "",
                      "**New claims**", *([f"- {c['agent']}: {c['claim']} ({c['confidence']:.0%} sure)" for c in new] or ["- none"]), "",
                      "**Tested today**", *([f"- {c['status']}: {c['claim']}" for c in tested] or ["- none"]), "",
                      "The full story is in the `diaries` folder.", "",
                      "Press **Merge** to make this public within 15 minutes. **Close** it to say no."])


def ask_for_approval(date):
    """Sends last night's results to you as a pull request. An unanswered one is updated, not repeated."""
    repo = private_repo()
    where = copy_of(repo)
    waiting = github("GET", repo, "/pulls", state="open", head=f"{repo.split('/')[0]}:{BRANCH}")
    git(where, "checkout", "-q", "-B", BRANCH, f"origin/{BRANCH}" if waiting else "origin/main")
    results = json.loads((config.STATE / "outbox" / "results.json").read_text())
    out = where / "for_approval"
    (out / "brains").mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=1))
    for name in TEAM:                                    # a copy of each brain, so anyone can check the dates later
        brain = config.STATE / "brains" / f"{name}.json"
        if brain.exists():
            shutil.copy(brain, out / "brains" / f"{name}.json")
    if not commit(where, "for_approval", f"Results up to {date}"):
        return "nothing new"
    git(where, "push", "-q", "--force", "origin", BRANCH)
    about = {"title": f"Results up to {date}", "body": summary(results)}
    if waiting:
        github("PATCH", repo, f"/pulls/{waiting[0]['number']}", **about)
        return waiting[0]["html_url"]
    return github("POST", repo, "/pulls", head=BRANCH, base="main", **about)["html_url"]


def release():
    """Copies the version you approved to the public page, once."""
    repo, public = private_repo(), setting("GITHUB_REPO")
    closed = github("GET", repo, "/pulls", state="closed", head=f"{repo.split('/')[0]}:{BRANCH}", sort="updated", direction="desc")
    approved = max((p for p in closed if p["merged_at"]), key=lambda p: p["merged_at"], default=None)
    marker = config.STATE / "released.txt"
    if approved is None or (marker.exists() and marker.read_text() == approved["merge_commit_sha"]):
        return "nothing approved since last time"
    source, target = copy_of(repo), copy_of(public)
    git(source, "checkout", "-q", "--detach", approved["merge_commit_sha"])
    git(target, "checkout", "-q", "-B", "main", "origin/main")
    shutil.copytree(source / "for_approval", target / "docs" / "data", dirs_exist_ok=True)
    if commit(target, "docs/data", f"{approved['title']} (approved {approved['merged_at'][:10]})"):
        git(target, "push", "-q", "origin", "main")
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(approved["merge_commit_sha"])
    return f"published: {approved['title']}"


if __name__ == "__main__":
    print(release())
