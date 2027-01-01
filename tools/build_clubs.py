#!/usr/bin/env python3
"""Generate the static per-club routes at /clubs/<slug>/index.html.

Each page carries its own title, meta description, canonical URL, Open
Graph / Twitter tags and SportsTeam JSON-LD, and renders — as plain,
crawlable HTML — the club's finishing-position distribution, its current
title / top-4 / relegation odds and every remaining fixture's
win/draw/loss probability.

The numbers come from the deployed model bundle (model.json) run through
the existing plsim engine (no engine changes): a Monte Carlo for the
position distribution and the same Poisson + Dixon-Coles score grid the
site uses for per-match outcomes. Regenerate after each recalibration:

    python3 tools/build_clubs.py
"""
import datetime
import html
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from plsim import models, simulate  # noqa: E402
from plsim.simulate import Aggregate  # noqa: E402

SIMS = 8000
SEED = 42
SITE = "https://plsimulation.netlify.app"


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def load_bundle():
    with open(os.path.join(ROOT, "model.json"), encoding="utf-8") as fh:
        return json.load(fh)


def run_montecarlo(teams, fixtures, rho, results):
    """Position distribution per club from the shared plsim engine."""
    model = models.make_model("poisson", teams)
    lambdas = []
    for i, md in enumerate(fixtures, start=1):
        for home, away in md:
            lh, la = model.lambdas(home, away)
            lambdas.append((i, home, away, lh, la))
    grids = simulate.fixture_grids(lambdas, dixon_coles=True, rho=rho)
    grids = simulate.pin_results(grids, results)
    agg = Aggregate(list(teams))
    rng = random.Random(SEED)
    for _ in range(SIMS):
        table, _res = simulate.simulate_season(grids, list(teams), rng)
        agg.add_season(table)
    return agg, model


def remaining_fixtures(team, fixtures, model, rho, results):
    played = {(r["md"], r["home"], r["away"]) for r in (results or [])}
    rows = []
    for i, md in enumerate(fixtures, start=1):
        for home, away in md:
            if team not in (home, away) or (i, home, away) in played:
                continue
            lh, la = model.lambdas(home, away)
            grid = models.score_grid(lh, la, True, rho)
            ph, pd, pa = models.outcome_probs(grid)
            is_home = home == team
            rows.append({
                "md": i, "opp": away if is_home else home, "home": is_home,
                "w": ph if is_home else pa, "d": pd, "l": pa if is_home else ph,
            })
    return rows


def pos_bars(pos_pct):
    """The 1st to 20th finishing histogram. Plain HTML, so the labels stay
    readable on a phone."""
    top = max(pos_pct) or 1
    mode = pos_pct.index(max(pos_pct))
    bars = "".join(
        f'<i style="height:{100 * v / top:.1f}%;opacity:{0.35 + 0.65 * v / top:.2f}" '
        f'title="{ordinal(i + 1)}: {v:.1f}%"></i>'
        for i, v in enumerate(pos_pct)
    )
    return (
        f'<div class="bars" role="img" aria-label="Most likely finish {ordinal(mode + 1)}, '
        f'{pos_pct[mode]:.0f}%">{bars}</div>'
        '<div class="ends" aria-hidden="true"><span>1st</span><span>10th</span><span>20th</span></div>'
    )


def ordinal(k):
    if 10 < k % 100 < 14:
        return f"{k}th"
    return f"{k}" + {1: "st", 2: "nd", 3: "rd"}.get(k % 10, "th")


def nice_date(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def fixture_html(r):
    w, l = round(r["w"] * 100), round(r["l"] * 100)
    d = 100 - w - l
    return (
        f'<div class="fx"><p>{e(r["opp"])} {"at home" if r["home"] else "away"}'
        f'<span>Matchday {r["md"]}</span></p>'
        f'<div class="split" aria-hidden="true"><span class="w" style="flex:{w}">{w}</span>'
        f'<span class="d" style="flex:{d}">{d}</span><span class="l" style="flex:{l}">{l}</span></div>'
        f'<span class="sr">Win {w}%, draw {d}%, lose {l}%</span></div>'
    )


def e(s):
    return html.escape(str(s), quote=True)


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{page_title}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{canonical}">
<meta name="robots" content="index,follow">
<meta property="og:type" content="website">
<meta property="og:title" content="{og_title}">
<meta property="og:description" content="{og_desc}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{site}/og-default.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{og_title}">
<meta name="twitter:description" content="{og_desc}">
<meta name="twitter:image" content="{site}/og-default.png">
<meta name="theme-color" content="#0b5a33">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="preload" href="/fonts/inter-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>
<script>(function(){{var t;try{{t=localStorage.getItem("plsim-theme")}}catch(_){{}}
if(t!=="dark"&&t!=="light")t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";
document.documentElement.dataset.theme=t}})();</script>
<style>
  /* Same look as the app. Inter, SIL Open Font License: /fonts/LICENSE.txt. */
  @font-face {{ font-family:'Inter'; font-weight:100 900; font-display:swap; src:url(/fonts/inter-latin-wght-normal.woff2) format('woff2'); }}
  :root {{ color-scheme:light; --bg:#f4f6f8; --surface:#fff; --surface-2:#eef1f4; --border:#dde2e6; --text-1:#10171e; --text-2:#4a5763; --accent:#0f6d3d; --on-accent:#fff; --blue:#2e6ac2; --on-blue:#fff; }}
  :root[data-theme="dark"] {{ color-scheme:dark; --bg:#0a0c0f; --surface:#111418; --surface-2:#1a2026; --border:#2a323b; --text-1:#e8ecf1; --text-2:#aab3be; --accent:#00d26a; --on-accent:#0a0c0f; --blue:#4f92ff; --on-blue:#0a0c0f; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--text-1); font:15px/1.5 'Inter',system-ui,sans-serif; }}
  h1,h2,p {{ margin:0; }}
  .wrap {{ max-width:760px; margin:0 auto; padding:0 14px 48px; }}
  a {{ color:var(--accent); font-weight:700; }}
  :focus-visible {{ outline:3px solid var(--accent); outline-offset:2px; }}
  .crumbs a {{ display:inline-flex; align-items:center; min-height:48px; text-decoration:none; }}
  .top {{ background:#0b5a33; color:#fff; border-radius:4px; padding:18px 16px; }}
  h1 {{ font-size:18px; font-weight:700; }}
  .big {{ display:flex; align-items:baseline; gap:10px; font-weight:600; margin:6px 0 10px; }}
  .big b {{ font-size:56px; font-weight:800; line-height:1; letter-spacing:-.03em; }}
  .top p {{ font-size:14px; }}
  .card {{ background:var(--surface); border:1px solid var(--border); border-radius:4px; padding:16px; margin-top:14px; }}
  h2 {{ font-size:18px; font-weight:700; letter-spacing:-.01em; margin-bottom:12px; }}
  .line {{ display:flex; justify-content:space-between; align-items:baseline; gap:12px; padding:6px 0; color:var(--text-2); }}
  .line b {{ font-size:20px; font-weight:800; color:var(--text-1); font-variant-numeric:tabular-nums; }}
  .bars {{ display:flex; align-items:flex-end; gap:2px; height:110px; }}
  .bars i {{ flex:1; min-height:1px; background:var(--accent); border-radius:2px 2px 0 0; }}
  .ends {{ display:flex; justify-content:space-between; font-size:13px; color:var(--text-2); margin-top:4px; }}
  .note,footer {{ color:var(--text-2); font-size:14px; margin-top:10px; }}
  .fx {{ border-top:1px solid var(--border); padding:10px 0; }}
  .fx p {{ display:flex; justify-content:space-between; gap:10px; margin-bottom:5px; font-weight:600; }}
  .fx p span {{ color:var(--text-2); font-weight:400; font-size:14px; }}
  .split {{ display:flex; gap:2px; height:22px; border-radius:4px; overflow:hidden; font-size:12px; font-weight:700; }}
  .split span {{ display:grid; place-items:center; min-width:30px; font-variant-numeric:tabular-nums; }}
  .w {{ background:var(--accent); color:var(--on-accent); }} .d {{ background:var(--surface-2); }} .l {{ background:var(--blue); color:var(--on-blue); }}
  .key {{ display:flex; gap:16px; font-size:13px; color:var(--text-2); margin-bottom:8px; }}
  .key i {{ display:inline-block; width:12px; height:12px; border-radius:3px; margin-right:6px; vertical-align:-1px; }}
  .sr {{ position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); }}
  footer {{ margin-top:22px; }}
</style>
<script type="application/ld+json">
{jsonld}
</script>
</head>
<body>
<div class="wrap">
  <nav class="crumbs"><a href="/">‹ All 20 clubs</a></nav>
  <main>
  <div class="top">
    <h1>{team}'s season forecast</h1>
    <div class="big"><b>{xpts:.0f}</b> points on average</div>
    <p>The most likely finish is {mlord}, in {mlpct:.0f}% of {sims:,} simulated 2026/27 seasons.{recal}</p>
  </div>
  <section class="card"><h2>{team}'s chances</h2>
    <div class="line"><span>Win the title</span><b>{title:.1f}%</b></div>
    <div class="line"><span>Finish in the top four</span><b>{top4:.1f}%</b></div>
    <div class="line"><span>Finish in the top seven</span><b>{europe:.1f}%</b></div>
    <div class="line"><span>Go down</span><b>{rel:.1f}%</b></div>
  </section>
  <section class="card"><h2>Where they finish</h2>
  {dist}
  <p class="note">A taller bar is a more likely finish.</p></section>
  <section class="card"><h2>Matches still to count</h2>
  <div class="key" aria-hidden="true"><span><i class="w"></i>Win %</span><span><i class="d"></i>Draw</span><span><i class="l"></i>Lose</span></div>
  {fixtures}
  <p class="note">Results go in every Monday, so a match played since then still shows here.</p></section>
  </main>
  <footer>
    <a href="/">Run the full simulator</a>
    <p class="note">Unofficial. Not connected to the Premier League or any club. Chances are estimates, not advice.</p>
  </footer>
</div>
</body>
</html>
"""


def build():
    bundle = load_bundle()
    teams = bundle["teams"]
    fixtures = bundle.get("fixtures")
    if not fixtures:
        sys.exit("model.json has no fixtures; cannot build club pages")
    rho = (bundle.get("constants") or {}).get("DC_RHO", -0.0855)
    results = bundle.get("results") or []
    season = bundle.get("season_state") or {}
    recal = ""
    if season.get("updated"):
        recal = f" Updated {nice_date(season['updated'])}."

    print(f"Running {SIMS:,} seasons for position distributions ...", flush=True)
    agg, model = run_montecarlo(teams, fixtures, rho, results)
    n = agg.n

    out_root = os.path.join(ROOT, "clubs")
    os.makedirs(out_root, exist_ok=True)
    written = []
    for team in teams:
        slug = slugify(team)
        pos_pct = [100 * c / n for c in agg.pos_counts[team]]
        title = 100 * agg.prob_position_range(team, 1, 1)
        top4 = 100 * agg.prob_position_range(team, 1, 4)
        europe = 100 * agg.prob_position_range(team, 1, 7)
        rel = 100 * agg.prob_position_range(team, 18, 20)
        xpts = agg.points_sum[team] / n
        mlpos = pos_pct.index(max(pos_pct)) + 1

        rows = remaining_fixtures(team, fixtures, model, rho, results)
        frows = "".join(fixture_html(r) for r in rows) or "<p>The season is complete.</p>"

        canonical = f"{SITE}/clubs/{slug}/"
        title_tag = f"{team} 2026/27 odds: Premier League title and relegation forecast | PL Simulator"
        desc = (
            f"{team}'s 2026/27 Premier League chances from {n:,} Monte Carlo seasons: "
            f"{title:.0f}% title, {top4:.0f}% top four, {rel:.0f}% relegation, plus every "
            f"remaining fixture's win/draw/loss odds."
        )
        og_desc = (
            f"{title:.0f}% title · {top4:.0f}% top four · {rel:.0f}% relegation, from {n:,} "
            f"simulated 2026/27 seasons, with per-fixture win/draw/loss odds."
        )
        jsonld = json.dumps({
            "@context": "https://schema.org",
            "@type": "SportsTeam",
            "name": team,
            "sport": "Association football",
            "url": canonical,
            "memberOf": {"@type": "SportsOrganization", "name": "Premier League"},
            "subjectOf": {
                "@type": "WebPage", "url": canonical,
                "description": desc,
            },
        }, indent=1)

        page = PAGE.format(
            page_title=e(title_tag), desc=e(desc), canonical=canonical, site=SITE,
            og_title=e(f"{team}: 2026/27 Premier League odds"), og_desc=e(og_desc),
            jsonld=jsonld, team=e(team), sims=n, recal=recal,
            title=title, top4=top4, europe=europe, rel=rel, xpts=xpts,
            dist=pos_bars(pos_pct), fixtures=frows,
            mlord=ordinal(mlpos), mlpct=max(pos_pct),
        )
        club_dir = os.path.join(out_root, slug)
        os.makedirs(club_dir, exist_ok=True)
        with open(os.path.join(club_dir, "index.html"), "w", encoding="utf-8") as fh:
            fh.write(page)

        # Machine-readable sibling: /clubs/<slug>.json
        club_json = {
            "name": team, "slug": slug, "url": canonical,
            "updated": season.get("updated"), "seasons": n,
            "odds": {"title": round(title, 2), "top4": round(top4, 2),
                     "europe": round(europe, 2), "relegation": round(rel, 2)},
            "expected_points": round(xpts, 1), "likely_position": mlpos,
            "position_distribution": [round(v, 3) for v in pos_pct],
            "remaining_fixtures": [
                {"md": r["md"], "opponent": r["opp"], "home": r["home"],
                 "win": round(r["w"], 4), "draw": round(r["d"], 4), "loss": round(r["l"], 4)}
                for r in rows
            ],
        }
        with open(os.path.join(out_root, f"{slug}.json"), "w", encoding="utf-8") as fh:
            json.dump(club_json, fh, separators=(",", ":"))
        written.append((slug, team, title, rel))

    # Index of all clubs for discovery: /clubs/index.json
    index = [{"slug": s, "name": t, "url": f"{SITE}/clubs/{s}/",
              "json": f"{SITE}/clubs/{s}.json", "title": round(ti, 2), "relegation": round(r, 2)}
             for s, t, ti, r in written]
    with open(os.path.join(out_root, "index.json"), "w", encoding="utf-8") as fh:
        json.dump({"updated": season.get("updated"), "clubs": index}, fh, separators=(",", ":"))

    print(f"Wrote {len(written)} club pages + JSON under clubs/:")
    for slug, team, title, rel in written:
        print(f"  /clubs/{slug}/ (+ .json)  — {team}: title {title:.1f}%, rel {rel:.1f}%")
    return [s for s, *_ in written]


if __name__ == "__main__":
    build()
