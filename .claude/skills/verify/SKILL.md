---
name: verify
description: Check a Plsimulator change by running the tests and engine, checking results are current and opening the page in a browser. Use before calling any code, model or data change done, and again after a deploy. Not needed for documents alone.
---

# Verify a Plsimulator change

Run everything from the repo root. This skill checks. It never merges, pushes or deploys.

## 1. Tests and engine

```bash
python3 -m unittest discover tests
python3 -m plsim montecarlo --sims 5000 --seed 1 --dixon-coles --teams teams_calibrated.json
```

Title chances should add up to about 100%, top four to 400% and relegation to 300%. Allow for rounding. Never weaken a test to get a pass.

## 2. Is the data current?

```bash
python3 .claude/skills/verify/freshness.py
```

It fails if the Monday job didn't run, or if a matchday that had started before the run has results missing. Check whether those games were postponed. If they were played, tell the owner before anything else. That fault reaches Gameweek Edge and Bookings Desk.

## 3. Open the page

```bash
python3 -m http.server 8124 > /tmp/sim.log 2>&1 & SERVER=$!
sleep 1
NODE_PATH="$(npm root -g)" node .claude/skills/verify/page-check.cjs http://127.0.0.1:8124 index.html
kill $SERVER
```

This loads the page at phone width and reports script errors and sideways overflow. It needs Playwright and Chrome.

Then open the tab you changed and try to break it:

- a simulation at the smallest and largest size
- a shared link with a bad setting in it
- a promoted club, and a club page under `clubs/`
- 390px wide

## 4. If a rating or probability changed

- Run `python3 -m plsim backtest --every 4` for a quick look, then the full `python3 -m plsim backtest`.
- Quote the change in RPS (forecast error, lower is better) with its interval.
- List the five biggest club moves before and after. Explain them.
- Check that Gameweek Edge and Bookings Desk still read `model.json`.

## 5. After a deploy the owner approved

- Confirm Netlify's live commit matches the merged commit.
- Open the live `model.json`. Check its `version` date and `season_state.played_md`.

Some cloud sessions can't reach the live site. If a check is refused, don't retry another way. Report "live site not checked".

## 6. Report

Keep it short:

- **Result:** pass, fail or part checked.
- **Ran:** each command and what it showed.
- **Tried to break:** what you tried and what happened.
- **Not checked:** anything skipped and why.

If something failed, give the actual error. Never report a check you didn't run.
