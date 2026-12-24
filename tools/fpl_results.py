"""Fill the current season's results from the official FPL fixtures feed.

Why this exists: the season file comes from openfootball, which is a
volunteer-maintained mirror. In 2026/27 it stopped at matchday 6, and the
weekly job kept refitting on the same 60 matches for nine weeks without
anyone noticing. The FPL API publishes every final score within minutes,
so it is now the source of truth for the season in progress; openfootball
still supplies the fixture calendar and the older seasons.

What it does:
- Fetches FPL ``bootstrap-static`` (club names) and ``fixtures``.
- For every finished fixture, writes the full-time score onto the matching
  "Home v Away" line of the openfootball season file. Each home/away pair
  happens once a season, so the pair is the key; matchday and date are left
  as the file has them.
- Where openfootball already has a score that disagrees with FPL, FPL wins
  and the correction is reported.

Run on its own (``python3 tools/fpl_results.py 2026-27``) or from
weekly_update.py, which also uses ``check_fresh`` to fail the job loudly
when results stop arriving.
"""

import datetime
import json
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plsim import calibrate as cal  # noqa: E402

# Tried in order. The official API first; Gameweek Edge's whitelisted proxy
# of the same API as a fallback when a runner's IP is refused.
FPL_BASES = (
    "https://fantasy.premierleague.com/api",
    "https://gameweekedge.co.uk/api/fpl",
)
USER_AGENT = "plsim-recalibrate (+https://plsimulation.netlify.app)"

# FPL club names -> the openfootball names used in the season file.
FPL_TO_OPENFOOTBALL = {
    "Arsenal": "Arsenal FC",
    "Aston Villa": "Aston Villa FC",
    "Bournemouth": "AFC Bournemouth",
    "Brentford": "Brentford FC",
    "Brighton": "Brighton & Hove Albion FC",
    "Burnley": "Burnley FC",
    "Chelsea": "Chelsea FC",
    "Coventry": "Coventry City FC",
    "Coventry City": "Coventry City FC",
    "Crystal Palace": "Crystal Palace FC",
    "Everton": "Everton FC",
    "Fulham": "Fulham FC",
    "Hull": "Hull City AFC",
    "Hull City": "Hull City AFC",
    "Ipswich": "Ipswich Town FC",
    "Ipswich Town": "Ipswich Town FC",
    "Leeds": "Leeds United FC",
    "Liverpool": "Liverpool FC",
    "Man City": "Manchester City FC",
    "Man Utd": "Manchester United FC",
    "Newcastle": "Newcastle United FC",
    "Nott'm Forest": "Nottingham Forest FC",
    "Spurs": "Tottenham Hotspur FC",
    "Sunderland": "Sunderland AFC",
    "West Ham": "West Ham United FC",
    "Wolves": "Wolverhampton Wanderers FC",
}

# A fixture line: optional kick-off time, "Home v Away", optional score.
_LINE_RE = re.compile(
    r"^(?P<lead>\s*(?:\d{1,2}[.:]\d{2}\s+)?)"
    r"(?P<home>\S.*?)\s+v\s+(?P<away>\S.*?)"
    r"(?P<score>\s+\d+-\d+(?:\s*\(\d+-\d+\))?)?\s*$"
)

# A season in progress may go this long without a league result (the
# longest international break is about 16 days) before the job fails.
MAX_RESULT_GAP_DAYS = 21

# A match is over about two hours after kick-off. One that kicked off longer
# ago than this and still has no final score is a missing result.
OVERDUE_HOURS = 4


def fixture_over(f):
    """Has this match been played to a finish?

    FPL says so in two stages. ``finished_provisional`` flips at the final
    whistle; ``finished`` flips only once bonus points and the gameweek data
    are settled, which can be days later. Waiting for the second made the
    21 December 2026 run miss a whole weekend that had been played. A score
    FPL later changes is corrected by the next run, because FPL always wins.
    """
    return bool(f.get("finished") or f.get("finished_provisional"))


def overdue_fixtures(fixtures, now):
    """Fixtures that kicked off over OVERDUE_HOURS ago with no final score.

    A postponed match has no kick-off time, or a later one, so it is not
    reported.
    """
    late = []
    for f in fixtures:
        ko = f.get("kickoff_time")
        if not ko:
            continue
        started = datetime.datetime.fromisoformat(ko.replace("Z", "+00:00"))
        has_score = (f.get("team_h_score") is not None
                     and f.get("team_a_score") is not None)
        if (now - started > datetime.timedelta(hours=OVERDUE_HOURS)
                and not (fixture_over(f) and has_score)):
            late.append(f)
    return late


def fetch_json(path, bases=FPL_BASES, timeout=60):
    """GET ``path`` from the first FPL base that answers; raise if none do."""
    errors = []
    for base in bases:
        url = f"{base.rstrip('/')}/{path.strip('/')}/"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{url}: {exc}")
    raise RuntimeError("FPL feed unreachable: " + "; ".join(errors))


def finished_results(bootstrap, fixtures):
    """{(home, away): (hg, ag, kickoff_date)} in openfootball names.

    Only fixtures that are over (see fixture_over) with both scores. Raises on a
    club name with no mapping, because silently dropping a club's results
    is exactly the failure this module exists to stop.
    """
    names = {}
    for t in bootstrap.get("teams", []):
        of = FPL_TO_OPENFOOTBALL.get(t["name"])
        if of is None:
            raise KeyError(f"no openfootball name for FPL club {t['name']!r}")
        names[t["id"]] = of
    out = {}
    for f in fixtures:
        if not fixture_over(f):
            continue
        hg, ag = f.get("team_h_score"), f.get("team_a_score")
        if hg is None or ag is None:
            continue
        ko = f.get("kickoff_time") or ""
        try:
            day = datetime.date.fromisoformat(ko[:10])
        except ValueError:
            day = None
        out[(names[f["team_h"]], names[f["team_a"]])] = (int(hg), int(ag), day)
    return out


def merge_into_text(text, results):
    """Write ``results`` onto the fixture lines of an openfootball file.

    Returns (new_text, filled, corrected, unmatched): counts of lines that
    gained a score and lines whose score was changed, plus the result keys
    that matched no line.
    """
    seen, filled, corrected = set(), 0, 0
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = _LINE_RE.match(line)
        if not m:
            continue
        key = (m.group("home").strip(), m.group("away").strip())
        if key not in results:
            continue
        seen.add(key)
        hg, ag, _day = results[key]
        score = m.group("score")
        if score:
            old = re.match(r"\s+(\d+)-(\d+)", score)
            if (int(old.group(1)), int(old.group(2))) == (hg, ag):
                continue
            corrected += 1
            body = line[:m.start("score")]
        else:
            filled += 1
            body = line.rstrip()
        lines[i] = f"{body}  {hg}-{ag}"
    unmatched = sorted(set(results) - seen)
    return "\n".join(lines), filled, corrected, unmatched


def patch_season_file(season, cache_dir="data", bootstrap=None, fixtures=None,
                      now=None):
    """Fill the season's top-flight file from FPL. Returns a summary dict."""
    path = os.path.join(cache_dir, f"{season}-{cal.DIVISION_FILES[1]}")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if bootstrap is None:
        bootstrap = fetch_json("bootstrap-static")
    if fixtures is None:
        fixtures = fetch_json("fixtures")
    results = finished_results(bootstrap, fixtures)
    new_text, filled, corrected, unmatched = merge_into_text(text, results)
    if new_text != text:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(new_text)
    played = sum(1 for _ in cal.parse_matches(new_text, season))
    latest = max((d for _h, _a, d in results.values() if d), default=None)
    unfinished = sum(1 for f in fixtures if not fixture_over(f))
    now = now or datetime.datetime.now(datetime.timezone.utc)
    short = {t["id"]: t["name"] for t in bootstrap.get("teams", [])}
    overdue = [f"{short[f['team_h']]} v {short[f['team_a']]} "
               f"({f['kickoff_time'][:10]})"
               for f in overdue_fixtures(fixtures, now)]
    summary = {"fpl_finished": len(results), "fpl_unfinished": unfinished,
               "filled": filled,
               "corrected": corrected, "unmatched": unmatched, "overdue": overdue,
               "played_in_file": played, "latest_result": latest}
    print(f"fpl results: {len(results)} finished on FPL, {filled} filled, "
          f"{corrected} corrected, {len(unmatched)} unmatched, "
          f"{played} now in {path}")
    return summary


def check_fresh(summary, today=None, season_live=None):
    """Problems that should fail the weekly job, as a list of strings.

    Empty means healthy. The job used to commit an unchanged refit every
    week; these are the conditions under which it must stop instead.
    """
    problems = []
    if summary is None:
        return ["the FPL results feed could not be read, so this week's "
                "results are unknown"]
    if summary["unmatched"]:
        pairs = ", ".join(f"{h} v {a}" for h, a in summary["unmatched"][:5])
        problems.append(f"{len(summary['unmatched'])} FPL results match no "
                        f"fixture in the season file ({pairs})")
    overdue = summary.get("overdue", [])
    if overdue:
        problems.append(f"{len(overdue)} matches have kicked off but have no "
                        f"final score ({', '.join(overdue[:5])})")
    if summary["played_in_file"] < summary["fpl_finished"]:
        problems.append(f"season file holds {summary['played_in_file']} "
                        f"results but FPL has {summary['fpl_finished']} finished")
    if season_live is None:  # under way: some games played, some to come
        season_live = (summary["fpl_finished"] > 0
                       and summary.get("fpl_unfinished", 0) > 0)
    today = today or datetime.date.today()
    latest = summary.get("latest_result")
    if season_live and latest and (today - latest).days > MAX_RESULT_GAP_DAYS:
        problems.append(f"newest result is from {latest}, "
                        f"{(today - latest).days} days ago")
    return problems


def main(argv):
    season = argv[1] if len(argv) > 1 else None
    if not season:
        print("usage: python3 tools/fpl_results.py 2026-27")
        return 2
    summary = patch_season_file(season)
    problems = check_fresh(summary)
    for p in problems:
        print(f"STALE: {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
