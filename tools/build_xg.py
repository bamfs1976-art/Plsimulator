"""Build compact per-match team-xG files from the vaastav FPL dataset.

Downloads per-gameweek player data (which carries FPL's official
expected_goals per player per match), sums it to team level per fixture,
and writes one small CSV per season to ``data/xg-SEASON.csv``:

    date,home,away,hg,ag,hxg,axg

Team names are normalised to the plsim canonical names so the
calibration can join them to the openfootball match records. Run
whenever the season's data needs refreshing (the weekly workflow does).

vaastav is a volunteer mirror and can stall: in 2026/27 it stopped at
matchday 10. For the season in progress, matches it lacks are filled from
FPL's own feed, which is where its numbers come from. A match that fails a
check is left out and named, never guessed, and the fit uses its goals.
"""

import collections
import csv
import io
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import fpl_results  # noqa: E402

SEASONS = ("2023-24", "2024-25", "2025-26")
BASE = "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data"

# FPL bootstrap team names -> plsim canonical names (clubs seen 2023-26)
FPL_NAMES = {
    "Arsenal": "Arsenal", "Aston Villa": "Aston Villa",
    "Bournemouth": "Bournemouth", "Brentford": "Brentford",
    "Brighton": "Brighton", "Chelsea": "Chelsea", "Everton": "Everton",
    "Fulham": "Fulham", "Liverpool": "Liverpool", "Man City": "Manchester City",
    "Man Utd": "Manchester United", "Newcastle": "Newcastle United",
    "Nott'm Forest": "Nottingham Forest", "Spurs": "Tottenham Hotspur",
    "Crystal Palace": "Crystal Palace", "Wolves": "Wolves",
    "West Ham": "West Ham", "Burnley": "Burnley", "Luton": "Luton",
    "Sheffield Utd": "Sheffield United", "Ipswich": "Ipswich Town",
    "Leicester": "Leicester", "Southampton": "Southampton",
    "Leeds": "Leeds United", "Sunderland": "Sunderland",
    "Coventry": "Coventry City", "Coventry City": "Coventry City",
    "Hull": "Hull City", "Hull City": "Hull City",
    "Ipswich Town": "Ipswich Town",
}
# Opponents on the pitch for the full match are marked with the xG their side
# conceded, so each team's total can be checked against the other side.
# The two can differ honestly, as rebounds are counted shot by shot for one
# and not the other: the widest of 760 team totals in 2025/26 was 1.17.
MAX_GAP = 1.5
MIN_PLAYERS = 11
RECHECK_GAMEWEEKS = 2    # FPL can revise the latest figures


def fetch_csv(url):
    with urllib.request.urlopen(url, timeout=120) as resp:
        return list(csv.DictReader(io.TextIOWrapper(resp, encoding="utf-8")))


def whole(text):
    """A score as an int. The source writes both "3" and "3.0"."""
    value = float(text)
    if value != int(value):
        raise ValueError(f"not a whole number of goals: {text!r}")
    return int(value)


def club(name):
    if name not in FPL_NAMES:
        raise KeyError(f"no plsim name for FPL club {name!r}")
    return FPL_NAMES[name]


def summarise(players):
    """(team xG, None) or (None, reason) for one match.

    ``players`` is a list of (side, minutes, xg, xgc) with side "h" or "a".
    """
    xg, used, conceded = {"h": 0.0, "a": 0.0}, collections.Counter(), {"h": [], "a": []}
    for side, minutes, x, c in players:
        xg[side] += x
        if minutes > 0:
            used[side] += 1
        if minutes >= 90:
            conceded[side].append(c)
    for side, other in (("h", "a"), ("a", "h")):
        if used[side] < MIN_PLAYERS:
            return None, f"only {used[side]} players listed for one side"
        if conceded[other] and abs(xg[side] - max(conceded[other])) > MAX_GAP:
            return None, (f"xG {xg[side]:.2f} against {max(conceded[other]):.2f} "
                          "conceded by the other side")
    return (round(xg["h"], 2), round(xg["a"], 2)), None


def row(date, home, away, hg, ag, xg):
    return {"date": date, "home": home, "away": away, "hg": str(hg), "ag": str(ag),
            "hxg": f"{xg[0]:.2f}", "axg": f"{xg[1]:.2f}"}


def from_vaastav(season):
    """{(home, away): row} for every complete match in the mirror."""
    teams = {int(r["id"]): club(r["name"]) for r in fetch_csv(f"{BASE}/{season}/teams.csv")}
    fixtures = {}
    for r in fetch_csv(f"{BASE}/{season}/fixtures.csv"):
        if (r.get("finished") or "").lower() == "true":
            fixtures[whole(r["id"])] = (
                (r.get("kickoff_time") or "")[:10], teams[whole(r["team_h"])],
                teams[whole(r["team_a"])], whole(r["team_h_score"]), whole(r["team_a_score"]))
    players = collections.defaultdict(list)
    for r in fetch_csv(f"{BASE}/{season}/gws/merged_gw.csv"):
        try:
            players[whole(r["fixture"])].append((
                "h" if (r.get("was_home") or "").lower() == "true" else "a",
                float(r.get("minutes") or 0), float(r.get("expected_goals") or 0),
                float(r.get("expected_goals_conceded") or 0)))
        except (KeyError, ValueError):
            continue
    out = {}
    for fid, (date, home, away, hg, ag) in fixtures.items():
        xg, why = summarise(players[fid])
        if xg:
            out[(home, away)] = row(date, home, away, hg, ag, xg)
        else:
            print(f"xG left out (mirror): {home} v {away}: {why}")
    return out


def from_fpl(have, fetch=fpl_results.fetch_json):
    """{(home, away): row} from FPL's feed for finished matches not in
    ``have``, plus the latest gameweeks again. Also returns how many matches
    have finished."""
    boot = fetch("bootstrap-static")
    teams = {t["id"]: club(t["name"]) for t in boot["teams"]}
    team_of = {e["id"]: e["team"] for e in boot["elements"]}
    done = [f for f in fetch("fixtures")
            if f.get("event") and fpl_results.fixture_over(f)
            and f.get("team_h_score") is not None and f.get("team_a_score") is not None]
    newest = max((f["event"] for f in done), default=0)
    want = collections.defaultdict(list)
    for f in done:
        pair = (teams[f["team_h"]], teams[f["team_a"]])
        if pair not in have or f["event"] > newest - RECHECK_GAMEWEEKS:
            want[f["event"]].append((f, pair))
    out = {}
    for gw, wanted in sorted(want.items()):
        by_id = {f["id"]: f for f, _ in wanted}
        players, doubt = collections.defaultdict(list), {}
        for e in fetch(f"event/{gw}/live")["elements"]:
            stats, games = e["stats"], [x["fixture"] for x in e.get("explain") or []]
            if not stats.get("minutes"):
                continue
            for fid in games:
                if fid not in by_id:
                    continue
                f = by_id[fid]
                if len(games) > 1:
                    # One total for two matches: it can't be split.
                    doubt[fid] = "a club played twice in the gameweek"
                    continue
                side = {f["team_h"]: "h", f["team_a"]: "a"}.get(team_of.get(e["id"]))
                xg = float(stats.get("expected_goals") or 0)
                if side is None:
                    # He has changed clubs since, so his side is unknown.
                    if xg > 0:
                        doubt[fid] = "a player has changed clubs since"
                    continue
                players[fid].append((side, stats["minutes"], xg,
                                     float(stats.get("expected_goals_conceded") or 0)))
        for f, (home, away) in wanted:
            xg, why = summarise(players[f["id"]])
            why = doubt.get(f["id"]) or why
            if why:
                print(f"xG left out (FPL): {home} v {away}, gameweek {gw}: {why}")
                continue
            out[(home, away)] = row((f.get("kickoff_time") or "")[:10], home, away,
                                    int(f["team_h_score"]), int(f["team_a_score"]), xg)
    return out, len(done)


def read(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return {(r["home"], r["away"]): r for r in csv.DictReader(fh)}


def build_season(season, current=False):
    """Write data/xg-SEASON.csv. A source that fails never removes a row."""
    out = os.path.join("data", f"xg-{season}.csv")
    rows, finished = read(out), None
    try:
        rows.update(from_vaastav(season))
    except Exception as exc:  # noqa: BLE001
        if not current:
            raise
        print(f"xG mirror skipped: {exc}")
    if current:
        try:
            filled, finished = from_fpl(rows)
            rows.update(filled)
        except Exception as exc:  # noqa: BLE001
            print(f"::warning::xG from FPL skipped: {exc}")
    if not rows:
        raise RuntimeError(f"no xG found for {season}")
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, ["date", "home", "away", "hg", "ag", "hxg", "axg"])
        w.writeheader()
        w.writerows(sorted(rows.values(), key=lambda r: r["date"]))
    print(f"{out}: {len(rows)} matches" + (f" of {finished} finished" if finished else ""))
    if finished and len(rows) < finished:
        print(f"::warning::xG is missing for {finished - len(rows)} of {finished} "
              "finished matches. Those use goals only.")


if __name__ == "__main__":
    asked = [a for a in sys.argv[1:] if not a.startswith("--")] or list(SEASONS)
    for season in asked:
        build_season(season, current="--current" in sys.argv and season == asked[-1])
