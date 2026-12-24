"""The FPL results fill and the stale-data alarm (tools/fpl_results.py)."""

import datetime
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plsim import calibrate as cal  # noqa: E402
from tools import fpl_results as fr  # noqa: E402

SEASON = "2026-27"
REAL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "data", f"{SEASON}-1-premierleague.txt")

TEXT = """▪ Matchday 6
  Mon Oct 12
    20:00  Coventry City FC        v Newcastle United FC     4-1 (1-0)


▪ Matchday 7
  Sat Oct 17
    12:30  Everton FC              v Chelsea FC
           Brighton & Hove Albion FC v Crystal Palace FC
"""

TEAMS = [(1, "Coventry"), (2, "Newcastle"), (3, "Everton"), (4, "Chelsea"),
         (5, "Brighton"), (6, "Crystal Palace")]
BOOT = {"teams": [{"id": i, "name": n} for i, n in TEAMS]}

# A small, self-contained season file for the patch/freshness tests. It must
# not read the real season file: the weekly job rewrites that file with the
# live results before the test step runs, so any test coupled to its contents
# (or to today's date) breaks the moment the season moves on. Matchday 6 is
# played; matchday 7 is still scoreless so a feed can backfill it.
SEASON_FIXTURE = """= English Premier League 2026/27

▪ Matchday 6
  Mon Oct 12 2026
    20:00  Coventry City FC        v Newcastle United FC     4-1 (1-0)
  Sun Oct 18 2026
    14:00  Arsenal FC              v Everton FC              2-1
    16:30  Liverpool FC            v Chelsea FC              1-1
    16:30  Tottenham Hotspur FC    v Sunderland AFC          3-0


▪ Matchday 7
  Sat Oct 17 2026
    12:30  Everton FC              v Chelsea FC
           Tottenham Hotspur FC    v Coventry City FC
"""


def fx(h, a, hg, ag, day="2026-10-17", finished=True, provisional=None):
    return {"team_h": h, "team_a": a, "team_h_score": hg, "team_a_score": ag,
            "finished": finished,
            "finished_provisional": finished if provisional is None else provisional,
            "kickoff_time": day + "T11:30:00Z"}


def at(day, hour=12):
    y, m, d = (int(x) for x in day.split("-"))
    return datetime.datetime(y, m, d, hour, tzinfo=datetime.timezone.utc)


class MergeTest(unittest.TestCase):
    def test_fills_a_scoreless_line_and_the_parser_reads_it(self):
        res = fr.finished_results(BOOT, [fx(3, 4, 1, 2)])
        text, filled, corrected, unmatched = fr.merge_into_text(TEXT, res)
        self.assertEqual((filled, corrected, unmatched), (1, 0, []))
        played = list(cal.parse_matches(text, SEASON))
        self.assertIn((7, datetime.date(2026, 10, 17), "Everton FC",
                       "Chelsea FC", 1, 2), played)

    def test_club_names_with_spaces_and_ampersands_match(self):
        res = fr.finished_results(BOOT, [fx(5, 6, 0, 0)])
        _t, filled, _c, unmatched = fr.merge_into_text(TEXT, res)
        self.assertEqual((filled, unmatched), (1, []))

    def test_fpl_corrects_a_wrong_openfootball_score(self):
        res = fr.finished_results(BOOT, [fx(1, 2, 3, 1, "2026-10-12")])
        text, filled, corrected, _u = fr.merge_into_text(TEXT, res)
        self.assertEqual((filled, corrected), (0, 1))
        scores = {(h, a): (hg, ag) for _m, _d, h, a, hg, ag
                  in cal.parse_matches(text, SEASON)}
        self.assertEqual(scores[("Coventry City FC", "Newcastle United FC")], (3, 1))

    def test_a_matching_score_is_left_alone(self):
        res = fr.finished_results(BOOT, [fx(1, 2, 4, 1, "2026-10-12")])
        text, filled, corrected, _u = fr.merge_into_text(TEXT, res)
        self.assertEqual((text, filled, corrected), (TEXT, 0, 0))

    def test_unfinished_and_scoreless_fixtures_are_ignored(self):
        res = fr.finished_results(BOOT, [fx(3, 4, None, None, finished=False),
                                         fx(5, 6, 1, 1, finished=False)])
        self.assertEqual(res, {})

    def test_a_match_over_but_not_yet_settled_counts(self):
        """The 21 December 2026 fault: a full weekend played, finished=False."""
        res = fr.finished_results(BOOT, [fx(3, 4, 1, 2, finished=False,
                                            provisional=True)])
        self.assertEqual(res[("Everton FC", "Chelsea FC")][:2], (1, 2))

    def test_a_match_in_play_does_not_count(self):
        live = fx(3, 4, 1, 0, finished=False)
        self.assertEqual(fr.finished_results(BOOT, [live]), {})

    def test_a_feed_without_the_provisional_flag_still_works(self):
        old = fx(3, 4, 1, 2)
        del old["finished_provisional"]
        self.assertEqual(len(fr.finished_results(BOOT, [old])), 1)

    def test_an_unknown_fpl_club_is_an_error_not_a_silent_drop(self):
        with self.assertRaises(KeyError):
            fr.finished_results({"teams": [{"id": 9, "name": "Nowhere"}]}, [])

    def test_every_2026_27_club_in_the_season_file_has_a_mapping(self):
        with open(REAL, encoding="utf-8") as fh:
            text = fh.read()
        clubs = {m.group(n).strip() for line in text.splitlines()
                 for m in [fr._LINE_RE.match(line)] if m for n in ("home", "away")}
        self.assertEqual(len(clubs), 20)
        self.assertTrue(clubs <= set(fr.FPL_TO_OPENFOOTBALL.values()),
                        clubs - set(fr.FPL_TO_OPENFOOTBALL.values()))


class PatchAndFreshnessTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        path = os.path.join(self.dir, f"{SEASON}-{cal.DIVISION_FILES[1]}")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(SEASON_FIXTURE)
        self.before = list(cal.parse_matches(SEASON_FIXTURE, SEASON))

    def tearDown(self):
        shutil.rmtree(self.dir)

    def _feed(self, extra):
        """An FPL feed holding every result already in the file, plus extra."""
        inv = {v: k for k, v in fr.FPL_TO_OPENFOOTBALL.items()}
        names = sorted({c for m in self.before for c in (m[2], m[3])})
        ids = {n: i + 1 for i, n in enumerate(names)}
        boot = {"teams": [{"id": i, "name": inv[n]} for n, i in ids.items()]}
        fixtures = [fx(ids[h], ids[a], hg, ag, str(d)) for _m, d, h, a, hg, ag
                    in self.before]
        fixtures += [fx(ids[h], ids[a], hg, ag, day) for h, a, hg, ag, day in extra]
        fixtures.append(fx(ids["Arsenal FC"], ids["Everton FC"], None, None,
                           "2027-05-23", finished=False))
        return boot, fixtures

    def test_backfill_adds_missing_matchdays_and_passes_the_check(self):
        boot, fixtures = self._feed([
            ("Everton FC", "Chelsea FC", 1, 2, "2026-10-17"),
            ("Tottenham Hotspur FC", "Coventry City FC", 2, 0, "2026-10-19")])
        s = fr.patch_season_file(SEASON, cache_dir=self.dir,
                                 bootstrap=boot, fixtures=fixtures)
        self.assertEqual(s["filled"], 2)
        self.assertEqual(s["played_in_file"], len(self.before) + 2)
        self.assertEqual(fr.check_fresh(s, today=datetime.date(2026, 10, 26)), [])

    def test_a_feed_with_no_recent_results_fails_the_check(self):
        boot, fixtures = self._feed([])
        s = fr.patch_season_file(SEASON, cache_dir=self.dir,
                                 bootstrap=boot, fixtures=fixtures)
        problems = fr.check_fresh(s, today=datetime.date(2026, 12, 21))
        self.assertEqual(len(problems), 1)
        self.assertIn("days ago", problems[0])

    def _late(self, day, now, **kw):
        boot, fixtures = self._feed([])
        ids = {t["name"]: t["id"] for t in boot["teams"]}
        f = fx(ids["Everton"], ids["Chelsea"], kw.pop("hg", None),
               kw.pop("ag", None), day or "2026-10-20", **kw)
        if day is None:
            f["kickoff_time"] = None
        s = fr.patch_season_file(SEASON, cache_dir=self.dir, bootstrap=boot,
                                 fixtures=fixtures + [f], now=now)
        return fr.check_fresh(s, today=now.date())

    def test_a_played_match_with_no_final_score_fails_within_days(self):
        problems = self._late("2026-10-20", at("2026-10-21"), finished=False)
        self.assertEqual(len(problems), 1)
        self.assertIn("Everton v Chelsea (2026-10-20)", problems[0])

    def test_a_finished_match_without_a_score_fails(self):
        self.assertEqual(len(self._late("2026-10-20", at("2026-10-21"))), 1)

    def test_a_match_still_in_play_is_not_a_fault(self):
        self.assertEqual(self._late("2026-10-20", at("2026-10-20", 13),
                                    finished=False, hg=1, ag=0), [])

    def test_a_postponed_match_is_not_a_fault(self):
        self.assertEqual(self._late(None, at("2026-10-21"), finished=False), [])

    def test_an_unreadable_feed_fails_the_check(self):
        self.assertTrue(fr.check_fresh(None))

    def test_the_off_season_is_not_stale(self):
        s = {"fpl_finished": 380, "fpl_unfinished": 0, "unmatched": [],
             "played_in_file": 380, "latest_result": datetime.date(2027, 5, 30)}
        self.assertEqual(fr.check_fresh(s, today=datetime.date(2027, 7, 20)), [])


if __name__ == "__main__":
    unittest.main()
