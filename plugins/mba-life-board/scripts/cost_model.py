#!/usr/bin/env python3
"""Rough monthly cost of the board, before (hourly sweep) and after (this plugin).

Shown as API-equivalent dollars, the clearest yardstick for how much of a plan's usage a
schedule burns. Plans don't publish limits in dollars, so read the result as "how heavy",
not as a bill. Every assumption is a named number below: change one and rerun.

An agent turn re-sends its whole context, so a run costs about
  turns x average context (cache reads) + new tokens (cache writes) + output.
"""
PRICE = {  # $ per million tokens: input, output, cache read; cache write = 1.25 x input
    "opus-5.5": (4.00, 20.00, 0.20),
    "sonnet-5.5": (2.00, 10.00, 0.10),
    "haiku-5.5": (0.10, 0.50, 0.01),  # cache-read price assumed at 10% of input
}


def run_cost(model, base_ctx, new_tokens, turns, output):
    p_in, p_out, p_read = PRICE[model]
    avg_ctx = base_ctx + new_tokens / 2           # context grows as tool results arrive
    reads = turns * avg_ctx
    writes = base_ctx + new_tokens + output        # each new token is written to cache once
    return (reads * p_read + writes * p_in * 1.25 + output * p_out) / 1e6


def before(model="opus-5.5"):
    # Hourly full sweep (agent/SWEEP.md) in a fresh session, every step every hour:
    # ~11 Gmail searches + thread reads, job sheet CSV, 3 calendars, CourseWorks, CampusGroups,
    # the whole board (items list), prefs, themes + briefing rethought from the whole board,
    # then batch writes of the changed items.
    per = run_cost(model, base_ctx=40_000, new_tokens=110_000, turns=45, output=25_000)
    return per, per * 24 * 30


def after():
    # Check on Haiku 3-4 times a day: Gmail since the cursor (subjects/snippets), calendars and
    # sheet go straight to the board script, which prints only what changed.
    check = run_cost("haiku-5.5", base_ctx=35_000, new_tokens=30_000, turns=18, output=6_000)
    # Daily brief on the stronger model: reads the compact view (one line per open item).
    brief = run_cost("opus-5.5", base_ctx=30_000, new_tokens=10_000, turns=5, output=5_000)
    month = check * 3.5 * 30 + brief * 30
    return check, brief, month


if __name__ == "__main__":
    for m in ("opus-5.5", "sonnet-5.5"):
        per, month = before(m)
        print(f"before ({m}): ${per:.2f} per sweep, ~${month:,.0f}/month at 24 sweeps a day")
    check, brief, month = after()
    print(f"after: ${check:.3f} per check (Haiku), ${brief:.2f} per daily brief (Opus), ~${month:,.0f}/month")
