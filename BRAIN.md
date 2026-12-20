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
| Paper trading only, for good | No code here can send an order |
| Public on GitHub from day one | Dated predictions can't be faked afterwards |

## The team (no two own the same thing)
- **Spread** owns what is earned by quoting.
- **Picked-off** owns what the price does in the next 60 seconds.
- **Coach** owns the rules for our own market maker. Locked until one lesson is proven.
- **Plain code** owns the sums, the statistics, the spending limit and the approval request.

## Where things stand (20 Dec 2026)
- [x] All the code is written, and tested on computer-made data
- [x] Example results page with the 3D graph
- [x] Simple rules have sat the practice exam (score in docs/data/exam.json)
- [x] Live feed checked on Cúán's laptop: in 2 minutes, 149 trades, 86 addresses, side letter 100% OK
- [ ] At least 5 real market makers found: `python -m mmd.look` after an hour or more of recording
- [x] Code on GitHub
- [x] Word diaries and private approval built, tested with a stand-in for the AI and for GitHub
- [ ] Private repo `market-making-diary` created (with a README)
- [ ] Server rented and recording
- [ ] Agents run with the real AI. **They never have been**, only with a stand-in
- [ ] AI agents sit the practice exam, then the final
- [ ] First real results approved
- [ ] Cúán can explain mmd/split.py and mmd/evidence.py without notes

On Cúán's Mac the project lives in `~/Documents/market-making-detective`.

## First look at real data (20 Dec 2026, a Sunday evening, 0.7 hours)
- 5,721 trades. 3 of the 15 biggest addresses passed, with about 6% of the volume between them.
- That count is too low to trust: the first version of `mmd.look` only checked the 15 biggest, which made 28% of the trades. It now checks everyone.
- Several big addresses fail only for being one-sided. Over 0.7 hours that may mean nothing. If it lasts a full day, they may be market makers who balance their position on another exchange, and the rule needs a think.

## Next step
1. Let the laptop record overnight. Don't rent the server yet.
2. `git pull`, then `python -m mmd.look` on a full day.
3. If 5 or more pass, rent the server. If not, settle the rule or the coin first. **Choose the rule before looking at who gets picked off**, or we'd be picking market makers to suit the answer.

## Things we got wrong, so we don't repeat them
- The first margin of error was too small when trades came in a few bursts. Fixed with Student's t and checked on weeks with nothing wrong.
- The first fake market had a problem on its "quiet" days that we hadn't meant to plant.
- A one-day exam was unfair: some problems couldn't be seen by anyone. It now uses seven days.
- Approval requests were first planned for the public repo, where anyone could have read them before he approved.
- The first `mmd.look` only checked the 15 biggest addresses, so it could miss market makers.
- One very uncertain market maker could hide everyone else's differences. Fixed with a weighted estimate.
