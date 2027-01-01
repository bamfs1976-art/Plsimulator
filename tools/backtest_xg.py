"""What does the target season's own xG add to the forecasts?

Walk-forward, fitted the way ``calibrate()`` serves ratings (see
tools/backtest_shrink.py, which this reuses). Each matchday is forecast twice
from the same earlier matches: once with the target season's xG left out, as
happened in 2026/27 when the import was broken, and once with it in. Earlier
seasons keep their xG both times. The difference gets a 95% interval from
resampling whole matchdays.

    python3 tools/backtest_xg.py
"""
import argparse
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest_shrink as bs  # noqa: E402
from plsim import backtest as bt  # noqa: E402
from plsim import calibrate as cal  # noqa: E402


def run(targets):
    rows = []
    for target in targets:
        y = int(target[:4])
        seasons = tuple(bs.season_str(y - k) for k in (2, 1, 0))
        matches = cal.load_matches(seasons, bs.DATA, download=False)
        cal.attach_xg(matches, bs.DATA)
        bare = [{k: v for k, v in m.items() if k not in ("hxg", "axg")}
                if m["season"] == target else m for m in matches]
        test = [m for m in matches if m["season"] == target and m["division"] == 1]
        have = sum(m.get("hxg") is not None for m in test)
        # A club yet to play this season still has last season's matches.
        clubs = sorted({m["home"] for m in test} | {m["away"] for m in test})
        for md in sorted({m["matchday"] for m in test}):
            group = [m for m in test if m["matchday"] == md]
            cutoff = min(m["date"] for m in group if m["date"])
            fits = {}
            for key, data in (("without", bare), ("with", matches)):
                train = [m for m in data if (m["date"] or datetime.date.min) < cutoff]
                fits[key] = bs.fit(train, cutoff, cal.DECAY_HALF_LIFE_DAYS,
                                   cal.SHRINK_MATCHES, clubs)
            for m in group:
                out = 0 if m["hg"] > m["ag"] else (1 if m["hg"] == m["ag"] else 2)
                r = {"target": target, "block": (target, md)}
                for key, (lam, rho) in fits.items():
                    probs, _, _ = bt._probs_from(*lam(m["home"], m["away"]), rho)
                    r[key] = bt.rps(probs, out)
                rows.append(r)
        print(f"  {target}: {len(test)} matches, {have} with xG")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--targets", nargs="+", default=["2024-25", "2025-26", "2026-27"])
    args = ap.parse_args()
    rows = run(args.targets)
    for name, sub in [(t, [r for r in rows if r["target"] == t]) for t in args.targets] + [("all", rows)]:
        e, lo, hi, verdict, n = bs.paired_interval(sub, "without", "with")
        mean = {k: sum(r[k] for r in sub) / len(sub) for k in ("without", "with")}
        print(f"{name:8} without {mean['without']:.4f}  with {mean['with']:.4f}  "
              f"change {e:+.4f}  ({lo:+.4f} to {hi:+.4f})  {verdict}, {n} matchdays")


if __name__ == "__main__":
    main()
