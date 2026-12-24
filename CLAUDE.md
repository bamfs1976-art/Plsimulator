# Plsimulator: brief for Claude

Premier League season simulator at plsimulation.netlify.app.
A Python engine using only the standard library (`plsim/`), and a static web page (`index.html`).

**Other apps depend on this one.** Gameweek Edge and Bookings Desk read `model.json`. A fault here reaches both.

## Merging and releasing

- The live branch is `claude/premier-league-simulator-6v0cc6`, not `main`. Pushing to it deploys the site.
- Work on another branch. Merge only when the owner says so. A yes covers that change only, not later ones.
- Before you call work done, run the `verify` skill (`.claude/skills/verify/SKILL.md`).

## Changing the model

- Write the test and its pass mark down before you run it.
- Judge on matches the fit never saw. `python3 -m plsim backtest` and `tools/backtest_shrink.py` do this.
- Resample whole matchdays for the interval. If it crosses zero, the result is "unclear", not "better".
- Report results that failed as well. Record both kinds in `README.md`.
- Changing any rating rule or probability needs the owner's yes, even when it passes.
- `index.html` and Bookings Desk's `assets/core.js` carry copies of the maths in `plsim/models.py`. Change one and the others need the same change.
- Never remove or rename a `model.json` field without checking both other apps.

## Data

- A robot refits the ratings on Mondays at 06:00 UTC. Matches played since then aren't in the ratings.
- In 2026/27 the results feed stalled at matchday 6 for nine weeks and nobody was told. Check freshness before you trust any output.
- A run can succeed and still miss the weekend just played. The run on 21 December 2026 skipped all of matchday 16, because it waited for FPL to settle bonus points. Fixed on 24 December.
- The weekly job must fail when results are stale. Never loosen that check to turn a run green.
- Never fill a gap with an invented result.
- Don't hand-edit `model.json`, `teams_calibrated.json` or `clubs/`. Scripts write them.

## Writing

British English, plain words and short sentences. No em dashes and no hype. No secrets in the repo, which is public.

## Where to look

- `README.md`: commands, models and every test result.
- `tools/weekly_update.py`: the Monday job, step by step.
- `IMPLEMENTATION_NOTES.md`: what was built and why.
