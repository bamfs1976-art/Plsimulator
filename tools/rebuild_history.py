"""Rebuild the 2026/27 odds history so each entry counts points already won.

A one-off repair, run on 1 January 2027. Until then snapshot_history.py
simulated every season from matchday 1 and ignored results.

Each entry is run again with two things from its own date:

- the ratings the model had that day, read from the commit that wrote it
- the results of every match dated before that day

Entries made before the first match were right already and are left alone.
This is a reconstruction. Between 5 October and 20 December the results feed
had stalled, so the model of the day didn't know all of these results, and
its ratings hadn't learned from them either.

Needs the full git history. Writes data/history.json and the copies of it in
model.json and index.html, and nothing else in those two files.

    python3 tools/rebuild_history.py            # check only
    python3 tools/rebuild_history.py --write
"""

import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_form  # noqa: E402
import snapshot_history as snap  # noqa: E402
from plsim import models, simulate  # noqa: E402
from plsim.fixtures import get_fixtures  # noqa: E402

PASS_MARK = 3.0          # points, set before the first run
KEYS = ("title", "top4", "rel")


def show(sha, path):
    out = subprocess.run(["git", "show", f"{sha}:{path}"],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def source_commits():
    """Date -> the oldest commit whose history holds that exact entry."""
    shas = subprocess.run(["git", "log", "--reverse", "--format=%H", "--", snap.PATH],
                          capture_output=True, text=True, check=True).stdout.split()
    found = {}
    for sha in shas:
        for entry in show(sha, snap.PATH):
            found.setdefault(json.dumps(entry, sort_keys=True), sha)
    return found


def odds(ratings, results):
    teams = dict(ratings)
    meta = teams.pop("_meta", {})
    matchdays, _dates, source = get_fixtures(list(teams))
    assert source == "official"
    agg = simulate.monte_carlo(models.make_model("poisson", teams), matchdays,
                               list(teams), snap.SIMS, seed=snap.SEED,
                               dixon_coles=True, rho=meta.get("rho"), results=results)
    return {t: {"title": round(100 * agg.prob_champion(t), 2),
                "top4": round(100 * agg.prob_top4(t), 2),
                "rel": round(100 * agg.prob_relegated(t), 2)} for t in teams}


def worst(a, b, scale=1):
    return max((abs(a[t][k] - scale * b[t][k]), t, k) for t in a for k in KEYS)


def main(write):
    with open(snap.PATH, encoding="utf-8") as fh:
        history = json.load(fh)
    commits = source_commits()
    played = build_form.played_matches("2026-27")
    assert all(m["date"] for m in played), "a result has no date"
    first = min(m["date"] for m in played).isoformat()
    out, failed = [], []
    for entry in history:
        date = entry["date"]
        if date <= first or date >= "2027-01-01":
            out.append(entry)
            print(f"{date}  kept")
            continue
        sha = commits[json.dumps(entry, sort_keys=True)]
        ratings = show(sha, "teams_calibrated.json")
        known = [m for m in played if m["date"].isoformat() < date]
        repro = worst(odds(ratings, None), entry["clubs"])
        new = odds(ratings, known)
        bundle = show(sha, "model.json")
        line = f"{date}  {len(known):3} results  old method {repro[0]:.1f} out"
        if repro[0] > PASS_MARK:
            failed.append(f"{date} saved ratings don't reproduce the entry: {repro}")
        key = lambda r: (r["md"], r["home"], r["away"], r["hg"], r["ag"])
        if bundle.get("stakes") and {key(r) for r in bundle.get("results") or []} == {key(r) for r in known}:
            gap = worst(new, bundle["stakes"]["clubs"], 100)
            line += f"  against its own stakes {gap[0]:.1f} out"
            if gap[0] > PASS_MARK:
                failed.append(f"{date} disagrees with stakes: {gap}")
        for k, total in (("title", 100), ("top4", 400), ("rel", 300)):
            got = sum(c[k] for c in new.values())
            if abs(got - total) > 0.2:
                failed.append(f"{date} {k} adds up to {got:.1f}")
        print(line)
        out.append({"date": date, "clubs": new})
    if failed:
        raise SystemExit("FAILED\n" + "\n".join(failed))
    today = snap.build_entry()
    out = [e for e in out if e["date"] != today["date"]] + [today]
    print(f"{today['date']}  today's entry added")
    if not write:
        print("checks passed; nothing written")
        return out
    with open(snap.PATH, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
        fh.write("\n")
    with open("model.json", encoding="utf-8") as fh:
        bundle = json.load(fh)
    bundle["odds_history"] = out
    with open("model.json", "w", encoding="utf-8") as fh:
        json.dump(bundle, fh, separators=(",", ":"))
    with open("index.html", encoding="utf-8") as fh:
        html = fh.read()
    html, n = re.subn(r"(ODDS_HISTORY = )\[.*?\n\];", lambda m: m.group(1) + json.dumps(out, indent=1) + ";",
                      html, flags=re.S)
    assert n == 1, "history block not found in index.html"
    with open("index.html", "w", encoding="utf-8") as fh:
        fh.write(html)
    print("written")
    return out


if __name__ == "__main__":
    main("--write" in sys.argv)
