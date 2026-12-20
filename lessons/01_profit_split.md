# Lesson 1: the profit split

This is the file an interviewer will open first: `mmd/split.py`. Allow 30 minutes. Do the exercises on paper before you run anything.

## The idea
One trade makes or loses money in three stages. Let `s` be +1 if the market maker bought and −1 if it sold.

| Piece | Formula | In words |
|---|---|---|
| Spread | s × (m0 − px) × size | How far from fair it traded |
| Picked off | s × (m1 − m0) × size | What the price did in the next 60 seconds |
| Inventory | s × (m2 − m1) × size | What it did after that |

`px` is the trade price. `m0`, `m1` and `m2` are the fair price just before the trade, 60 seconds later, and at the end of the day.

## Exercise 1
Fair price is 100. A market maker **sells** 2 coins at 100.04. A minute later the price is 100.10. At the end of the day it's 99.90. Find all three pieces and the total.

## Exercise 2
Show that the three pieces always add up to s × (m2 − px) × size. (One line of algebra.)

## Exercise 3
Open `mmd/split.py` and find the line for each piece. Then change `seconds=60` to `seconds=5` in your head. Which pieces change? Which can't?

## Exercise 4
Run `pytest -k "cent or cash"`. Two tests check the total in two different ways. What does each one do?

## What an interviewer will ask
1. Why 60 seconds? What would you expect at 1 second, or 10 minutes?
2. Why use the price just *before* the trade for m0, not the price at the same moment?
3. A market maker shows a big inventory loss. Why don't you call that a mistake?
4. Is being picked off the same as trading against someone with inside information?

<details><summary>Answers</summary>

**1.** s = −1. Spread = −1 × (100 − 100.04) × 2 = **+0.08**. Picked off = −1 × (100.10 − 100) × 2 = **−0.20**. Inventory = −1 × (99.90 − 100.10) × 2 = **+0.40**. Total = **+0.28**. Check: −1 × (99.90 − 100.04) × 2 = 0.28.

**2.** (m0 − px) + (m1 − m0) + (m2 − m1) = m2 − px, because m0 and m1 cancel.

**3.** Spread can't change, because it doesn't use m1. Picked off and inventory both change, by equal and opposite amounts. The total can't change.

**4.** The "cent" test adds up the three pieces. The "cash" test ignores them, and instead follows cash paid and coins held to the end of the day.

**Interview questions.** (1) It's a choice, so show the result at several times: that's what the 3D graph is for. Very short misses slow moves, very long picks up noise that has nothing to do with the trade. (2) The price stamped at the same moment may already include the trade's own effect, which would hide part of the cost. (3) It may have hedged on another exchange, where we can't see it. (4) No. Someone reading Binance half a second faster will do it using only public information.
</details>
