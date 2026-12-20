# Market Making Detective

**Which market makers get picked off, and why?** A small team of AI agents investigates every night. Each claim they make is then tested on data that didn't exist when they made it.

> **Status, December 2026:** the code is written and tested on computer-made data. The page in `docs/` shows **example data**, not real results. Recording of live data is about to start.

## The problem
A market maker earns the gap between its buying and selling prices. It loses when someone who knows more trades with it just before the price moves. Trading firms study this every day on their own private data. Hyperliquid shows the buyer's and seller's address on every trade, so here it can be studied in public, across several market makers at once.

## How it works
1. **Record** every trade, plus prices on Hyperliquid and Binance.
2. **Split** each market maker's result into spread, picked off and inventory. The three add up to the total exactly (`mmd/split.py`).
3. **Investigate.** Two agents each own one of those numbers and can't see the other's.
4. **Test.** Each claim gets one verdict, from the 7 days after it was made. The test compares a market maker with its own normal and with everyone else (`mmd/evidence.py`). It is plain statistics, with no AI.
5. **Use it.** Once a claim is proven, a coach agent turns it into a rule for a paper market maker, which is replayed with and without the rule.
6. **Keep a diary.** Each agent has its own Word document with a plain-English entry for every night (`mmd/diary.py`). The steps and numbers come from the code's log, and the AI's own summary is kept separate.
7. **Publish**, after a person approves. Until then the results sit in a private repo (`mmd/publish.py`).

| Agent | Owns | Can't see |
|---|---|---|
| Spread | What is earned by quoting | What the price did next |
| Picked-off | The 60 seconds after a trade | How wide anyone quotes |
| Coach | Rules for our own market maker | Anything not yet proven |

## Does it need AI?
That is a question to test. The agents have to beat a **simple-rules opponent**, which tries every market maker in every single situation and corrects for how many it tried. Both sit the same exam: computer-made weeks with one planted problem, or none.

Practice paper, 160 weeks (20 of each kind):

| | Simple rules | AI agents |
|---|---|---|
| Planted problems found | 42% (59 of 140) | not sat yet |
| False alarms | 0 of 20 quiet weeks | not sat yet |

The simple rules find every quote that is too tight, and most problems caused by large trades or one clever trader. They miss most problems tied to one hour or to fast markets. They can't score on a mix of two causes, because they only ever look at one at a time. That is where the AI has room to add something, or not.

## Limits
- Hedges on other exchanges, fees, rebates and overnight positions are invisible here, so nobody is judged on inventory.
- An address isn't a person. One firm may use several.
- Paper fills are estimates. Ours count only when a real trade goes straight through our price.
- The exam's weeks are simpler than real markets. A good exam score is necessary, not sufficient.

## Run it
```bash
python3 -m venv .venv && source .venv/bin/activate     # needs Python 3.11 or newer
pip install -r requirements.txt
pytest                              # about a minute and a half
python -m mmd.recorder --check      # 2 minutes: is the live feed working?
python -m mmd.look                  # who counts as a market maker in today's recording?
python -m mmd.example               # fills the web page with example data
python -m mmd.example --diaries examples     # three example diaries
python -m mmd.exam                  # the simple rules sit the practice paper
```
Server setup is in [SETUP.md](SETUP.md).

Written with AI help. Paper trading only: nothing here can place an order.
