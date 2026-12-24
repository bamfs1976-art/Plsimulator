"""Print how current model.json is. Exits 1 if it looks out of date.

    python3 .claude/skills/verify/freshness.py

Two checks: did the weekly job run, and did it pick up every matchday that
had already kicked off? The second matters because a run can succeed and
still miss the weekend just played.
"""
import collections
import datetime
import json
import sys

MAX_AGE_DAYS = 8  # the job runs weekly, on Mondays

with open("model.json", encoding="utf-8") as f:
    model = json.load(f)
state = model["season_state"]
updated = datetime.date.fromisoformat(state["updated"])
age = (datetime.date.today() - updated).days
have = collections.Counter(r["md"] for r in model["results"])
games = state["teams"] // 2

print(f"model.json updated {updated} ({age} days ago)")
print(f"season {state['label']}: {len(model['results'])} results, "
      f"latest matchday {state['played_md']}")

problems = []
if state["live"] and age > MAX_AGE_DAYS:
    problems.append("the Monday job has not updated the model")
for md, day in sorted(model["fixture_dates"].items(), key=lambda x: int(x[0])):
    started = datetime.date.fromisoformat(day)
    if started < updated and have[int(md)] < games:
        problems.append(f"matchday {md} started {started} but only "
                        f"{have[int(md)]} of {games} results are in "
                        "(missing, or postponed)")

for p in problems:
    print("CHECK:", p)
if not problems:
    print("Up to date as of the last run.")
sys.exit(1 if problems else 0)
