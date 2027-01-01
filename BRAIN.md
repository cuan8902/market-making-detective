# Project brain

Read this first, every session. Update it last, every session. Keep it to one page.

## Goal
Show which market makers on Hyperliquid get picked off, find out why, and test whether the lessons make our own paper market maker better. It has to stand up to questions in a trading interview.

## Decisions, and why
| Decision | Why |
|---|---|
| Watch many market makers, not one | With one, you can't tell its mistakes from a bad day for everyone |
| Judge only spread and picked-off, never inventory | They may hedge on other exchanges, where we can't see it |
| Compare with their own normal AND with everyone else | Either one alone blames people for things that happen to everybody |
| The sceptic is code, not AI | One AI checking another shares its blind spots |
| Claims are tested once, on the 7 days after they're made | Stops us explaining the past and calling it a prediction |
| AI must beat a simple-rules opponent | Otherwise the AI isn't adding anything |
| Agents run alone, Cúán approves what goes public | His name is on it. Results wait in a private repo, because requests in a public repo can be read by anyone |
| One Word diary per agent, private | So he can follow each day. Steps and numbers come from the code's log, and only "In its own words" is the AI |
| Once a maker is chosen, keep it on every day it trades (29 Dec) | Picking a fresh top 10 each day froze 9 of 20 makers. Dropping a maker on days it fails the rule also throws away its worst days |
| Paper trading only, for good | No code here can send an order |
| Public on GitHub from day one | Dated predictions can't be faked afterwards |

## The team (no two own the same thing)
- **Spread** owns what is earned by quoting.
- **Picked-off** owns what the price does in the next 60 seconds.
- **Coach** owns the rules for our own market maker. Locked until one lesson is proven.
- **Plain code** owns the sums, the statistics, the spending limit and the approval request.

## Where things stand (29 Dec 2026, later)
- [x] All the code is written, and tested on computer-made data
- [x] Example results page with the 3D graph
- [x] Simple rules have sat the practice exam (score in docs/data/exam.json)
- [x] Live feed checked on Cúán's laptop: in 2 minutes, 149 trades, 86 addresses, side letter 100% OK
- [x] At least 5 real market makers found: 11 on 23 Dec, 10 on 24 Dec (full days, rule unchanged)
- [x] Code on GitHub
- [x] Word diaries and private approval built, tested with a stand-in for the AI and for GitHub
- [x] Private repo `market-making-diary` created (with a README)
- [x] Server rented and recording (25 Dec, 20:26 UTC). Keys in `/etc/detective.env`, all three tested OK. Web page turned on
- [x] 2D dashboard `docs/dashboard.html` (26 Dec): each market maker's day hour by hour, and what each agent did overnight. Empty "no real data yet" until a real night is approved, and it refuses example files
- [x] Nightly timer back on (26 Dec). Runs at 00:20 UTC every night since 27 Dec
- [x] Agents run with the real AI: 4 real nights so far (25 to 28 Dec data), all finished, no claims, under 1 cent a night
- [ ] AI agents sit the practice exam, then the final
- [x] First real results approved (diary PR 1 and PR 2 merged). Diary PR 3 (up to 28 Dec, no claims) waits for him
- [x] Frozen-maker fix merged (PR 7, 1 Jan). 25 to 28 Dec re-done on the server: 24, 24, 23, 24 makers, 10 passed each day, the rest kept from before
- [ ] Cúán can explain mmd/split.py and mmd/evidence.py without notes

On Cúán's Mac the project lives in `~/Documents/market-making-detective`.

## Real data so far (Cúán's Mac, rule unchanged)
| Day | Hours really recorded | Market makers |
|---|---|---|
| 20 Dec | 0.7 | 3 (old code, top 15 only) |
| 22 Dec | about 6 (laptop asleep the rest) | not trusted |
| 23 Dec | 24 | 11 |
| 24 Dec | 24 | 10 |
| 25 Dec | 15.5 so far | 6 (partial day) |

- The same 5 pass on 23, 24 and 25 Dec: 0xecb63caa, 0xa382fa9f, 0x4e60e3a4, 0x7b7f72a2, 0x49ba9baa. We don't know who is behind any of them.
- 0xc179e039 passed before and failed on 25 Dec. Watch whether that lasts.
- Weakness: "active enough" counts any hour with a trade, even an hour that was barely recorded. So a day with gaps can let people through too easily. Fix not decided; the rule is unchanged.
- Weakness: 23 Dec had 11 pass but `max_makers = 10`, so the agents would drop one. Fine for now, but say so if asked.
- 23 Dec was meant to stay unseen as the check day for a rule change. It has now been looked at, so if the rule changes, the check day must be a new day (the first full server day).
- Lesson: check `git log -1` on the Mac before trusting a result. On 24 Dec it was still running the old top-15 code.

## The server
- Hetzner CX23 in Nuremberg: x86, 2 processors, 4 GB, 40 GB disk, Ubuntu 24.04. About €7.40 a month including VAT, plus €0.62 for the IPv4 address.
- Log in from the Mac with `ssh root@<server IP>` (SSH key, no password). The IP is in the Hetzner console, and is kept out of this public repo on purpose.
- The AI is limited three ways: $10 a month in config.toml, auto-reload off, and only $20 of credit loaded.
- The GitHub token works only on the two repos, with Contents and Pull requests set to read and write. It expires on about 25 Mar 2027, so renew it before then.

## Real nights so far (checked 29 Dec)
- 4 nights, 3 agents, zero claims. Coach still off (needs one proven claim first). Recording clean: 0.2% lost on 28 Dec, none on 27 Dec.
- **Big weakness, now biting:** makers are picked per day (top 10 by volume). A maker outside a day's top 10 gets no new fills, but stays in the table with its old numbers. On 28 Dec, 9 of 20 makers are frozen (D, G, H, I, J, M, O, P, Q, R). H has had 1,464 fills since 25 Dec, P 19,541 since 26 Dec.
- So the Spread agent's best lead (H and P don't widen in fast markets, z went -1 to -2.25) is built on frozen data. The z rose because other makers changed, not because H or P did.
- Also: re-testing the same lead every night on overlapping days is a form of peeking. The 3.5 bar helps, but count the tries.
- Picked-off agent's lead: Maker T (new on 28 Dec, -7.9 bps on 1,792 fills), worst in fast markets (z -2.1). One day only.
- Fixed 29 Dec: z used to come back as 0.0 when there were under 3 independent 5-minute pieces, and diaries called that "no more than noise". Now z is `null`, the diary says "not enough independent data to test", and the sceptic gives "not enough data".
- `brains` is null in results.json while the brain files have notes. Check whether that is meant.

## What changed on 29 Dec (frozen-maker PR)
- `makers.choose()`: newcomers still need to pass the rule and be in that day's top 10. Anyone already in `state/makers.json` is kept on every day they trade, pass or fail. The day's note now says `passed_today` and `kept_from_before`.
- The exam's `prepare()` does the same, so the exam matches the nightly run. The practice score in docs/data/exam.json was made with the old rule. Nobody has re-run it.
- `fair_z()` returns None instead of 0 when it can't tell. Agent notes can be 1,000 characters (was 200), and a cut note ends in "…".
- Weakness: the list only grows. A maker that stops quoting stays on it, which is fine for its own numbers but slowly widens "everyone else".
- Weakness: re-doing 25 to 28 Dec with today's list uses makers first seen later (e.g. Maker T on 25 Dec). That chooses who to watch with hindsight. It doesn't change anyone's numbers, but say so if asked.
- The H and P lead gets re-tested on corrected data. Count that as another try, not a fresh start.

## Next step
1. Re-do 29, 30 and 31 Dec the same way on the server (delete `data/fills/<day>.pkl.gz` and `.json`, then `python -m mmd.nightly --date <day> --no-ai --no-publish`, oldest first). Those nights ran before PR 7 was pulled, so they still have frozen makers.
2. From 1 Jan's night on, the agents see unfrozen data. Treat the H and P lead as a new try, and count it.
3. Decide the "active enough" fix **before** looking at who gets picked off, and check it on a day nobody has looked at yet.
4. Stop recording on the Mac once the server has a full day.

## The dashboard (added 26 Dec)
- Reads the same `docs/data/results.json` as the main page, so it only changes when Cúán presses Merge.
- `results.json` now also holds `day` (newest day, 24 hourly rows per maker: trades, $ traded, $ spread, $ picked off, distance from fair in bps) and `overnight` (per agent: ran / broke / switched off / did not run, steps, tools used, claims made and tested, AI cost).
- The full nightly report, with error messages, is kept on the server in `state/nights/<date>.json`. Error messages never go public, because they can show server file paths.
- Weakness: we can't see anyone's quotes, only their trades. "Distance from fair" is the nearest stand-in, and the page says so.
- Weakness: an hour with no trades looks flat on the profit chart, whether nobody traded or the recorder was down. The gap share is shown, but not which hours.

## The 3D team view (added 27 Dec)
- `docs/agents3d.html`, linked from the dashboard. Reads the same approved `docs/data/results.json`, and shows "No real data yet" until there is one. Refuses example files.
- A node pulses if its agent **ran on the last approved night**. It is not live: nothing we publish says what an agent is doing right now.
- three.js 0.170.0 comes from a CDN (jsdelivr), pinned by hash. If it can't load, the text cards still show.
- Restyled as a dark sci-fi console (27 Dec, PR 5): starfield, neon curved links, code tags on each node (SPR, PKO, CCH, SCP), UTC clock, a claim log along the bottom. The clock is the visitor's own clock, not a feed. The log only lists claims from the approved file.
- `agents3d.html?sample=1` shows made-up numbers for judging the design, under a red "Sample data · not real" banner. They live only inside the page, never in results.json or the diaries. Never screenshot sample mode for the CV without the banner in view.

## Things we got wrong, so we don't repeat them
- The first margin of error was too small when trades came in a few bursts. Fixed with Student's t and checked on weeks with nothing wrong.
- The first fake market had a problem on its "quiet" days that we hadn't meant to plant.
- A one-day exam was unfair: some problems couldn't be seen by anyone. It now uses seven days.
- Approval requests were first planned for the public repo, where anyone could have read them before he approved.
- The first `mmd.look` only checked the 15 biggest addresses, so it could miss market makers.
- One very uncertain market maker could hide everyone else's differences. Fixed with a weighted estimate.
- We trusted results without checking the Mac had the latest code, or how many hours were really recorded (22 Dec looked like 23 hours, but was about 6).
- A GitHub token was shown in a chat screenshot while setting up. It was deleted and replaced at once. Never screenshot a page or file that shows a key.
