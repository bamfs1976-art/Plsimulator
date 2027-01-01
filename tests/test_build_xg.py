"""The expected goals import: score formats, the FPL fill and its refusals."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tools import build_xg as bx  # noqa: E402

TEAMS = [{"id": 1, "name": "Arsenal"}, {"id": 2, "name": "Hull City"},
         {"id": 3, "name": "Everton"}]


def fixture(fid, gw, h, a, hg=2, ag=1, **extra):
    return {"id": fid, "event": gw, "team_h": h, "team_a": a, "team_h_score": hg,
            "team_a_score": ag, "finished": True, "kickoff_time": "2026-12-26T15:00:00Z",
            **extra}


def side(first_id, games, xg, conceded):
    """Eleven players; the first has all the xG."""
    return [{"id": first_id + i,
             "stats": {"minutes": 90, "expected_goals": str(xg if i == 0 else 0),
                       "expected_goals_conceded": str(conceded)},
             "explain": [{"fixture": g} for g in games]} for i in range(11)]


def feed(fixtures, live, moved=()):
    elements = [{"id": t * 100 + i, "team": t} for t in (1, 2, 3) for i in range(11)]
    for e in elements:
        if e["id"] in moved:
            e["team"] = 3
    data = {"bootstrap-static": {"teams": TEAMS, "elements": elements}, "fixtures": fixtures}
    data.update({f"event/{gw}/live": {"elements": els} for gw, els in live.items()})
    return lambda path: data[path]


def quiet(fn, *args, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        value = fn(*args, **kw)
    return value, out.getvalue()


class Parsing(unittest.TestCase):
    def test_scores_written_either_way(self):
        self.assertEqual([bx.whole("3"), bx.whole("3.0")], [3, 3])
        with self.assertRaises(ValueError):
            bx.whole("2.5")

    def test_unknown_club_is_an_error(self):
        with self.assertRaises(KeyError):
            bx.club("Atlantis")


class FromFpl(unittest.TestCase):
    good = side(100, [7], 1.8, 0.9) + side(200, [7], 0.9, 1.8)

    def test_fills_a_missing_match(self):
        (rows, done), _ = quiet(bx.from_fpl, {}, feed([fixture(7, 18, 1, 2)], {18: self.good}))
        self.assertEqual(done, 1)
        self.assertEqual(rows[("Arsenal", "Hull City")],
                         {"date": "2026-12-26", "home": "Arsenal", "away": "Hull City",
                          "hg": "2", "ag": "1", "hxg": "1.80", "axg": "0.90"})

    def test_unfinished_match_is_ignored(self):
        f = fixture(7, 18, 1, 2, finished=False)
        (rows, done), _ = quiet(bx.from_fpl, {}, feed([f], {}))
        self.assertEqual((rows, done), ({}, 0))

    def test_refuses_to_split_two_games_in_one_week(self):
        live = side(100, [7, 8], 1.8, 0.9) + side(200, [7], 0.9, 1.8)
        (rows, _), said = quiet(bx.from_fpl, {}, feed([fixture(7, 18, 1, 2)], {18: live}))
        self.assertEqual(rows, {})
        self.assertIn("played twice", said)

    def test_refuses_when_a_scorer_has_moved_club(self):
        (rows, _), said = quiet(
            bx.from_fpl, {}, feed([fixture(7, 18, 1, 2)], {18: self.good}, moved={100}))
        self.assertEqual(rows, {})
        self.assertIn("changed clubs", said)

    def test_refuses_a_total_the_other_side_contradicts(self):
        live = side(100, [7], 0.2, 0.9) + side(200, [7], 0.9, 2.9)
        (rows, _), said = quiet(bx.from_fpl, {}, feed([fixture(7, 18, 1, 2)], {18: live}))
        self.assertEqual(rows, {})
        self.assertIn("conceded", said)


class Gaps(unittest.TestCase):
    def test_missing_matches_are_announced_and_old_rows_kept(self):
        old = bx.row("2026-08-22", "Arsenal", "Everton", 1, 0, (1.0, 0.5))
        here = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                os.mkdir("data")
                with mock.patch.object(bx, "from_vaastav",
                                       return_value={("Arsenal", "Everton"): old}), \
                        mock.patch.object(bx, "from_fpl", return_value=({}, 3)):
                    _, said = quiet(bx.build_season, "2026-27", True)
                self.assertIn("::warning::xG is missing for 2 of 3", said)
                with mock.patch.object(bx, "from_vaastav", side_effect=OSError("down")), \
                        mock.patch.object(bx, "from_fpl", side_effect=OSError("down")):
                    _, said = quiet(bx.build_season, "2026-27", True)
                self.assertIn("::warning::xG from FPL skipped", said)
                self.assertEqual(len(bx.read("data/xg-2026-27.csv")), 1)
            finally:
                os.chdir(here)


if __name__ == "__main__":
    unittest.main()
