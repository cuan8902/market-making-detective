"""One Word document per agent, updated every night, newest day first.

Two voices, kept apart on purpose:
  - "What it did", the findings and the chart are written by THIS CODE from the log, so they are
    what really happened.
  - "In its own words" is written by the AI. It is usually right, but it is the part to question."""
import json
from datetime import datetime

import matplotlib
from docx import Document
from docx.enum.text import WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from . import config, stats
from .brain import Brain
from .evidence import fits
from .team import TEAM

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (must come after the line above)

CHARTS_KEPT = 14        # older days keep their words but lose the picture, so the file stays small
BLUE, GREY, INK = "#257de0", "#b9bec7", "#191919"
NAMES = {"spread": "Spread agent", "picked_off": "Picked-off agent", "coach": "Coach"}
NUMBER = {"spread": "what is earned for quoting", "picked_off": "what the price does in the 60 seconds after a trade"}
GROUPS = {"maker": "market makers", "hour": "hours of the day", "size": "trade sizes", "speed": "market speeds",
          "binance": "what Binance had just done", "taker": "who they traded with"}
TOOLS_EXPLAINED = [
    ("Compared", "breakdown", "Averages the agent's own number for each group. Shows where to look, but proves nothing."),
    ("Tested", "compare", "Takes away what is normal for that market maker, and for everyone in that situation. What's left is the real gap."),
    ("Claimed", "make_claim", "Writes down a prediction. It can't be changed, and is tested on the next 7 days."),
    ("Tried a rule", "try_rule", "Replays past days with our paper market maker, with and without the rule."),
    ("Sent a rule", "submit_rule", "Like a claim, but for a rule. It's tested on the next 7 days."),
    ("Noted", "save_note", "Adds one line to the agent's own brain."),
]


# --- turning the log into plain English -------------------------------------------------

def situation(condition):
    words = {("speed", "fast"): "when the market is moving fast", ("speed", "normal"): "when the market is moving normally",
             ("speed", "calm"): "when the market is calm", ("size", "large"): "on large trades", ("size", "medium"): "on medium trades",
             ("size", "small"): "on small trades", ("binance", "moved_against"): "when Binance has already moved against them",
             ("binance", "moved_in_favour"): "when Binance has already moved their way", ("binance", "quiet"): "when Binance is quiet"}
    parts = []
    for name, value in (condition or {}).items():
        if name == "hour":
            parts.append(f"between {value} and {(int(value[:2]) + 1) % 24:02d}:00 UTC")
        elif name == "taker":
            parts.append("against occasional traders" if value == "occasional" else f"when trading with address {value}")
        else:
            parts.append(words.get((name, value), f"when {name} is {value}"))
    return " and ".join(parts) or "overall"


def rule_words(rule):
    action = "stay out" if rule["action"] == "stay_out" else f"quote {float(rule.get('times') or 0):g} times wider"
    return f"{action} {situation(rule['condition'])}"


def strength(z):
    if z is None:
        return "not enough independent data to test"
    z = abs(z)
    return "very strong" if z >= 5 else "strong" if z >= 3.5 else "weak" if z >= 2 else "no more than noise"


def evidence(z):
    if z is None:
        return "There is not enough independent data to test it (too few separate 5-minute pieces)."
    return f"The evidence is {strength(z)} (z = {z})."


def step(entry):
    """One line of the log, as a sentence."""
    if "stopped" in entry:
        return f"Stopped: {entry['stopped']}."
    tool, asked, answer = entry["tool"], entry["asked"], entry["answer"]
    if isinstance(answer, str) and ("Error" in answer or answer.startswith(("No tool", "Refused"))):
        return f"Asked for something it can't have, and was told no. ({answer})"
    if tool == "breakdown":
        what = "Compared the market makers with each other" if asked["by"] == "maker" else \
               f"Compared {GROUPS[asked['by']]} for {asked.get('maker') or 'all market makers together'}"
        if not answer:
            return f"{what}, but there were too few trades."
        rows = [(name.replace("_", " "), r["bps"]) for name, r in answer.items()]
        text = f"{what}. Lowest: {rows[0][0]} at {rows[0][1]:+.2f} bps."
        top = "Highest" if len(rows) < 25 else "Highest of the 25 lowest"
        return text + (f" {top}: {rows[-1][0]} at {rows[-1][1]:+.2f} bps." if len(rows) > 1 else "")
    if tool == "compare":
        gap = answer["excess_bps"]
        return (f"Tested {asked['maker']} {situation(asked['condition'])}. Once normal behaviour is taken away, it is "
                f"{abs(gap):.2f} bps {'worse' if gap < 0 else 'better'}. " + evidence(answer['z']))
    if tool == "make_claim":
        return f"Claimed: {asked['claim']} {answer}"
    if tool == "try_rule":
        a, b = answer["without"], answer["with_rule"]
        return (f"Tried a rule: {rule_words(asked)}. On past days, paper profit went from ${a['profit']:,.0f} to ${b['profit']:,.0f}, "
                f"with {b['trades']:,} trades instead of {a['trades']:,}. The evidence is {strength(answer['z'])} (z = {answer['z']}).")
    if tool == "submit_rule":
        return f"Sent a rule to be tested: {rule_words(asked)}. {answer}"
    if tool == "save_note":
        return f"Noted for next time: {asked['text']}"
    return f"Used {tool}."


def result_words(case):
    said = f"“{case['claim']}” (made on {nice(case['made_on'])}, {case['confidence']:.0%} sure)"
    r = case.get("result") or {}
    if case["status"] == "not enough data":
        return f"Couldn't be tested, because there wasn't enough data: {said}"
    if "gain" in r:
        return f"{case['status'].capitalize()}: {said}. On 7 new days it changed paper profit by ${r['gain']:+,.0f}."
    if r.get("excess_bps") is not None:
        return f"{case['status'].capitalize()}: {said}. On 7 new days the gap was {r['excess_bps']:+.2f} bps. Luck alone would give a result like this {often(r['p'])}."
    return f"{case['status'].capitalize()}: {said}"


def often(p):
    return "less than 1 time in 1,000" if p < 0.001 else f"about {p:.1%} of the time"


def nice(date):
    d = datetime.fromisoformat(date)
    return f"{d:%A} {d.day} {d:%B %Y}"


# --- the chart --------------------------------------------------------------------------

def chart(name, fills, claims, log, path):
    """Draws the day's main point. Returns the caption, or None if there is nothing to draw."""
    tried = [e for e in log if e.get("tool") == "try_rule" and isinstance(e["answer"], dict)][-4:]
    if name == "coach":
        if not tried:
            return None
        sent = [rule_words(c["rule"]) for c in claims]
        labels = [rule_words(e["asked"]) for e in tried]
        bars(path, ["no rule"] + [x.replace(" when ", "\nwhen ").replace(" between ", "\nbetween ") for x in labels],
             [tried[0]["answer"]["without"]["profit"]] + [e["answer"]["with_rule"]["profit"] for e in tried],
             [GREY] + [BLUE if x in sent or not sent else GREY for x in labels], "Paper profit, $", "{:,.0f}")
        return "Our paper market maker on past days, with each rule it tried." + (" Blue is the one it sent to be tested." if sent else "")
    if fills is None:
        return None
    metric = TEAM[name]["owns"]
    average = lambda f: stats.average_bps(f[metric], f.notional, f.t)[0]
    if claims and len(claims[0]["condition"]) == 1:
        maker, (by, value) = claims[0]["maker"], next(iter(claims[0]["condition"].items()))
        mine = fills.maker == maker
        groups = [value] if by == "taker" else sorted(fills[by].unique(), key=lambda g: ORDER.get(g, str(g)))
        pairs = [(g, average(fills[mine & fits(fills, {by: g})]), average(fills[~mine & fits(fills, {by: g})])) for g in groups]
        pair_bars(path, pairs, maker)
        return f"{maker} (blue) against everyone else (grey), across {GROUPS[by]}, in bps. The claim is about what happens {situation({by: value})}."
    makers = sorted(fills.maker.unique())
    named = {c["maker"] for c in claims}
    bars(path, makers, [average(fills[fills.maker == m]) for m in makers], [BLUE if m in named or not named else GREY for m in makers], "bps")
    return f"Each market maker over the last 7 days: {NUMBER[name]}, in bps."


ORDER = {"calm": "1", "normal": "2", "fast": "3", "small": "1", "medium": "2", "large": "3",
         "moved_against": "1", "quiet": "2", "moved_in_favour": "3"}


def frame(rows):
    fig, ax = plt.subplots(figsize=(6.3, 0.75 + 0.34 * rows), dpi=130)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GREY)
    ax.tick_params(length=0, colors=INK, labelsize=9)
    ax.axvline(0, color=INK, lw=0.8)
    ax.invert_yaxis()
    ax.margins(x=0.16)
    return fig, ax


def finish(fig, ax, names, xlabel, path):
    ax.set_yticks(range(len(names)), [str(n).replace("_", " ") for n in names])
    ax.set_xlabel(xlabel, fontsize=9, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.92) if fig.legends else None)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def bars(path, names, values, colours, xlabel, style="{:+.2f}"):
    fig, ax = frame(len(names))
    ax.bar_label(ax.barh(range(len(names)), values, color=colours, height=0.62), [style.format(v) for v in values], padding=4, fontsize=9, color=INK)
    finish(fig, ax, names, xlabel, path)


def pair_bars(path, pairs, maker):
    fig, ax = frame(len(pairs) * 1.7)
    for shift, which, colour, who in ((-0.19, 1, BLUE, maker), (0.19, 2, GREY, "Everyone else")):
        values = [p[which] for p in pairs]
        marks = ax.barh([i + shift for i in range(len(pairs))], values, color=colour, height=0.35, label=who)
        ax.bar_label(marks, [f"{v:+.2f}" for v in values], padding=4, fontsize=8, color=INK)
    fig.legend(loc="upper right", ncols=2, fontsize=8, frameon=False)
    finish(fig, ax, [p[0] for p in pairs], "bps", path)


# --- saving a day, and building the document --------------------------------------------

def folder():
    return config.STATE / "diary"


def add_day(name, date, log, claims=(), fills=None, facts=None, problem=None):
    """Saves one agent's day. Doing the same day again replaces it, so nothing appears twice."""
    words = next((e["asked"] for e in reversed(log) if e.get("tool") == "finish"), {})
    picture = folder() / "charts" / f"{name}-{date}.png"
    try:
        caption = chart(name, fills, list(claims), log, picture)
    except Exception as e:                       # a chart that won't draw must not cost us the day's entry
        caption, problem = None, problem or f"The chart couldn't be drawn ({type(e).__name__})."
    clean = lambda text: "".join(c for c in str(text) if c.isprintable() or c == "\n")[:1500]      # Word refuses control characters
    entry = {"date": date, "words": {k: clean(words.get(k, "")) for k in ("summary", "worth_noticing", "next_time")},
             "steps": [clean(step(e)) for e in log if e.get("tool") != "finish"],
             "claims": [{k: c[k] for k in ("id", "claim", "confidence")} for c in claims],
             "results": [result_words(c) for c in Brain(name).data["cases"] if c.get("tested_on") == date],
             "caption": caption, "facts": facts or [], "problem": problem}
    path = folder() / f"{name}.json"
    days = [d for d in (json.loads(path.read_text()) if path.exists() else []) if d["date"] != date]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(days + [entry], key=lambda d: d["date"]), indent=1))


def build(name, example=False):
    """Writes the whole Word document again from the saved days. Returns its path."""
    path = folder() / f"{name}.json"
    days = json.loads(path.read_text())[::-1] if path.exists() else []
    doc = Document()
    page(doc)
    doc.add_heading(f"{NAMES[name]}: daily diary", 0)
    if example:
        p = doc.add_paragraph()
        p.add_run("EXAMPLE. Computer-made trading, and a script in place of the AI. Nothing here is a real finding.").bold = True
    doc.add_paragraph(TEAM[name]["job"] + " Newest day first.")
    for d in days:
        one_day(doc, name, d, with_chart=d in days[:CHARTS_KEPT])
    doc.add_heading("How to read this", 1)
    note = doc.add_paragraph("“In its own words” is written by the AI. Everything else is written by the code from a log of what really "
                      "happened. If the two disagree, believe the code. 1 bps is 0.01% of the amount traded.")
    note.paragraph_format.keep_with_next = True
    table = doc.add_table(rows=1, cols=3)
    table.style = "Light Grid Accent 1"
    used = ("try_rule", "submit_rule", "save_note") if name == "coach" else ("breakdown", "compare", "make_claim", "save_note")
    file = {"try_rule": "coach.py", "submit_rule": "coach.py"}
    for cell, text in zip(table.rows[0].cells, ("In the diary", "In the code", "What it does")):
        cell.text = text
    for word, tool, meaning in TOOLS_EXPLAINED:
        if tool in used:
            for cell, text in zip(table.add_row().cells, (word, f"{tool}, in mmd/{file.get(tool, 'ai.py')}", meaning)):
                cell.text = text
    table.autofit = False
    for row in table.rows:
        for cell, width in zip(row.cells, (3, 4.8, 8.2)):
            cell.width = Cm(width)
            cell.paragraphs[0].paragraph_format.keep_with_next = row is not table.rows[-1]       # keeps the table on one page
    for column, width in zip(table.columns, (3, 4.8, 8.2)):
        column.width = Cm(width)
    out = folder() / f"{NAMES[name].replace(' ', '-')}-diary.docx"
    doc.save(out)
    return out


def page(doc):
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Cm(2.5)
    for style, size, before, after in (("Normal", 11, 0, 6), ("Title", 24, 0, 10), ("Heading 1", 16, 20, 6), ("Heading 2", 12, 10, 3),
                                       ("List Number", 11, 0, 4), ("List Bullet", 11, 0, 4)):
        f = doc.styles[style]
        f.font.name, f.font.size, f.font.color.rgb = "Arial", Pt(size), RGBColor(0x19, 0x19, 0x19)
        fonts = f.element.get_or_add_rPr().get_or_add_rFonts()
        for kind in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn(f"w:{kind}"), None)
        f.paragraph_format.space_before, f.paragraph_format.space_after = Pt(before), Pt(after)
        f.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE


def one_day(doc, name, d, with_chart):
    doc.add_heading(nice(d["date"]), 1)

    def section(title, lines, style="List Bullet"):
        if lines:
            doc.add_heading(title, 2)
            for line in lines:
                doc.add_paragraph(line, style=style)

    if d["problem"]:
        doc.add_paragraph().add_run(d["problem"]).bold = True
    if d["words"]["summary"]:
        section("In its own words", [d["words"]["summary"]], "Normal")
    if d["steps"]:
        doc.add_heading("What it did", 2)
        for i, line in enumerate(d["steps"], 1):          # typed numbers, so each day starts again at 1
            p = doc.add_paragraph(f"{i}.\t{line}")
            p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Cm(0.9), Cm(-0.9)
            p.paragraph_format.tab_stops.add_tab_stop(Cm(0.9))
            p.paragraph_format.space_after = Pt(4)
    picture = folder() / "charts" / f"{name}-{d['date']}.png"
    if with_chart and d["caption"] and picture.exists():
        doc.add_heading("How it looks", 2)
        shape = doc.add_picture(str(picture), width=Cm(16))
        shape._inline.docPr.set("descr", d["caption"])
        doc.paragraphs[-1].paragraph_format.keep_with_next = True
        doc.add_paragraph(d["caption"])
    if d["steps"]:
        section("What it found", [f"{c['claim']} It is {c['confidence']:.0%} sure. ({c['id']}, to be tested on the next 7 days)" for c in d["claims"]]
                or ["Nothing worth claiming today. That's normal on most days."])
    section("Results that came in today", d["results"])
    if d["words"]["worth_noticing"]:
        section("Worth noticing", [d["words"]["worth_noticing"]], "Normal")
    if d["words"]["next_time"]:
        section("What it plans to look at next", [d["words"]["next_time"]], "Normal")
    section("Behind the scenes", d["facts"])
