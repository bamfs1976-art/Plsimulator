"""Print how current model.json is. Exits 1 if it looks out of date.

    python3 .claude/skills/verify/freshness.py

Three checks: did the weekly job run, and did it pick up every matchday that
had already kicked off? The second matters because a run can succeed and
still miss the weekend just played. The third is expected goals: without them
the ratings quietly use goals alone, which happened for half of 2026/27.
"""
import collections
import csv
import datetime
import json
import os
import sys

MAX_AGE_DAYS = 8  # the job runs weekly, on Mondays
MAX_XG_BEHIND = 20  # two matchdays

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

path = f"data/xg-{state['season']}.csv"
xg = 0
if os.path.exists(path):
    with open(path, encoding="utf-8") as f:
        xg = sum(1 for _ in csv.DictReader(f))
print(f"expected goals: {xg} of {len(model['results'])} matches")
if len(model["results"]) - xg > MAX_XG_BEHIND:
    problems.append("expected goals are more than two matchdays behind, so "
                    "the ratings use goals alone for those matches")

for p in problems:
    print("CHECK:", p)
if not problems:
    print("Up to date as of the last run.")
sys.exit(1 if problems else 0)
