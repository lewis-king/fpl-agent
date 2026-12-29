"""Does the forecast underrate the most expensive players, and would a fix pay?

Written 29 Dec 2026. The GW16 audit left a watch item: over three past
seasons players at £12m or more scored 0.8 a week above their forecast.
This script asks whether that is a property of the model or of two men.

1. Forecast error by price band, each season, margins clustered by Gameweek.
2. The same £12m+ rows by player and season, which is the honest sample.
3. Decision test: each week build the best £100m squad, XI and captain on the
   forecast, with and without a boost to £12m+ players, and score it on what
   happened. The "learned" column takes the boost for each season from the
   other two seasons only.
4. This season's published forecasts by price band.

Usage: .venv/bin/python scripts/research_premium_bias.py
Research only: nothing here is loaded by normal forecasts.
"""

import json
from collections import defaultdict
from pathlib import Path

import duckdb
import httpx
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

BACKTEST = Path("data/model/forecasts/rolling-backtest.parquet")
DECISIONS = Path("data/decisions/weekly")
REPORT = Path("reports/premium-forecast-bias.md")
API = "https://fantasy.premierleague.com/api"
BANDS = ((3.5, 6.0), (6.0, 8.0), (8.0, 10.0), (10.0, 12.0), (12.0, 20.0))
PREMIUM = 12.0
BOOSTS = (0.5, 1.0, 1.5)
QUOTA = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
STARTERS = {"GK": (1, 1), "DEF": (3, 5), "MID": (2, 5), "FWD": (1, 3)}
BUDGET = 100.0
BENCH_WEIGHT = 0.1


def _gap(residuals, groups):
    """Mean and 95% half-width, clustered by group."""
    residuals = np.asarray(residuals, float)
    mean = residuals.mean()
    sums = defaultdict(float)
    for value, group in zip(residuals, groups, strict=True):
        sums[group] += value - mean
    return mean, 1.96 * np.sqrt(sum(v * v for v in sums.values())) / len(residuals)


def _band_table(rows, title):
    lines = [f"**{title}**", "", "| Price | Forecasts | Forecast | Actual | Gap (95%) |",
             "|---|---:|---:|---:|---:|"]
    for low, high in BANDS:
        keep = [r for r in rows if low <= r["price"] < high]
        if len(keep) < 5:
            continue
        mean, half = _gap([r["actual"] - r["forecast"] for r in keep], [r["week"] for r in keep])
        label = f"£{low:g}m to £{high:g}m" if high < 20 else f"£{low:g}m and over"
        lines.append(f"| {label} | {len(keep)} | {np.mean([r['forecast'] for r in keep]):.2f} | "
                     f"{np.mean([r['actual'] for r in keep]):.2f} | {mean:+.2f} ± {half:.2f} |")
    return [*lines, ""]


def _past_rows():
    query = f"""
        SELECT season, event_number, element, player_name, position, team_id,
               market_price / 10.0, target_points, expected_points, p_play
        FROM '{BACKTEST}' WHERE market_price IS NOT NULL
    """
    keys = ("season", "event", "element", "name", "position", "team", "price", "actual",
            "forecast", "p_play")
    rows = [dict(zip(keys, row, strict=True)) for row in duckdb.sql(query).fetchall()]
    for row in rows:
        row["week"] = (row["season"], row["event"])
    return rows


def _best_squad(players, score):
    """Squad of 15, XI and captain that maximise ``score``; returns (xi, captain)."""
    n = len(players)
    value = np.array([score(p) for p in players])
    # variables: in squad, starts, captain
    cost = -np.concatenate([BENCH_WEIGHT * value, (1 - BENCH_WEIGHT) * value, value])
    rows, low, high = [], [], []

    def add(coefficients, lo, hi):
        row = np.zeros(3 * n)
        for index, coefficient in coefficients:
            row[index] = coefficient
        rows.append(row)
        low.append(lo)
        high.append(hi)

    add([(i, p["price"]) for i, p in enumerate(players)], 0, BUDGET)
    for position, count in QUOTA.items():
        members = [i for i, p in enumerate(players) if p["position"] == position]
        add([(i, 1) for i in members], count, count)
        lo, hi = STARTERS[position]
        add([(n + i, 1) for i in members], lo, hi)
    add([(n + i, 1) for i in range(n)], 11, 11)
    add([(2 * n + i, 1) for i in range(n)], 1, 1)
    for team in {p["team"] for p in players}:
        add([(i, 1) for i, p in enumerate(players) if p["team"] == team], 0, 3)
    for i in range(n):
        add([(n + i, 1), (i, -1)], -1, 0)  # a starter is in the squad
        add([(2 * n + i, 1), (n + i, -1)], -1, 0)  # the captain starts
    result = milp(cost, constraints=LinearConstraint(np.array(rows), low, high),
                  integrality=np.ones(3 * n), bounds=Bounds(0, 1))
    chosen = np.round(result.x).astype(int)
    xi = [i for i in range(n) if chosen[n + i]]
    return xi, int(np.argmax(chosen[2 * n:]))


def decision_test(rows, learned):
    weeks = defaultdict(list)
    for row in rows:
        if row["forecast"] >= 1.5:  # keeps each week's problem small
            weeks[row["week"]].append(row)
    variants = {"none": lambda season: 0.0, **{f"+{b:g}": (lambda season, b=b: b) for b in BOOSTS},
                "learned": lambda season: learned[season]}
    scores = {name: {} for name in variants}
    premium_xi = defaultdict(list)
    for week, players in sorted(weeks.items()):
        if week[1] < 4:  # the rolling forecast needs a few weeks of the season
            continue
        for name, boost in variants.items():
            extra = boost(week[0])
            xi, captain = _best_squad(
                players, lambda p, e=extra: p["forecast"] + (e if p["price"] >= PREMIUM else 0.0))
            scores[name][week] = (sum(players[i]["actual"] for i in xi)
                                  + players[captain]["actual"])
            premium_xi[name].append(sum(players[i]["price"] >= PREMIUM for i in xi))
    return scores, premium_xi


def _this_season():
    with httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0"}) as client:
        bootstrap = client.get(f"{API}/bootstrap-static/").json()
        finished = [e["id"] for e in bootstrap["events"] if e["finished"]]
        price = {p["id"]: p["now_cost"] / 10.0 for p in bootstrap["elements"]}
        live = {event: {e["id"]: e["stats"]["total_points"]
                        for e in client.get(f"{API}/event/{event}/live/").json()["elements"]}
                for event in finished}
    rows = []
    for event in finished:
        files = sorted((DECISIONS / f"event-{event}").glob("*.json"),
                       key=lambda p: p.stat().st_mtime)
        if not files:
            continue
        decision = json.loads(files[-1].read_text(encoding="utf-8"))
        for row in decision.get("event_player_forecasts", {}).values():
            player = int(row["element"])
            if float(row.get("fixture_count", 1)) != 1 or player not in live[event]:
                continue
            rows.append({"week": event, "name": row["player_name"],
                         "price": float(row["market_price"]) / 10.0
                         if row.get("market_price") else price.get(player, 0.0),
                         "forecast": float(row["expected_points"]),
                         "p_play": float(row["p_play"]), "actual": live[event][player]})
    return rows


def main():
    rows = _past_rows()
    starters = [r for r in rows if r["forecast"] >= 3.0 and r["p_play"] >= 0.8]
    seasons = sorted({r["season"] for r in rows})
    out = ["# Does the forecast underrate the most expensive players?", "",
           ("Generated by `scripts/research_premium_bias.py`. Likely starters only "
           "(forecast of 3+ points, 80%+ to play). Every past forecast was made before its match."),
           "", "## 1. Forecast error by price", ""]
    out += _band_table(starters, "Three past seasons together")
    for season in seasons:
        out += _band_table([r for r in starters if r["season"] == season], season)

    premium = [r for r in starters if r["price"] >= PREMIUM]
    by_player = defaultdict(list)
    for row in premium:
        by_player[(row["season"], row["name"])].append(row["actual"] - row["forecast"])
    out += ["## 2. Who the £12m+ players are", "",
            "| Season | Player | Forecasts | Gap a week |", "|---|---|---:|---:|"]
    means = []
    for (season, name), gaps in sorted(by_player.items()):
        out.append(f"| {season} | {name} | {len(gaps)} | {np.mean(gaps):+.2f} |")
        if len(gaps) >= 10:
            means.append(np.mean(gaps))
    means = np.array(means)
    half = 2.571 * means.std(ddof=1) / np.sqrt(len(means)) if len(means) == 6 else float("nan")
    out += ["", (f"Treating each player's season as one observation ({len(means)} of them with "
            f"10+ forecasts): **{means.mean():+.2f} ± {half:.2f}** a week."), ""]

    learned = {}
    for season in seasons:
        others = [r["actual"] - r["forecast"] for r in premium if r["season"] != season]
        learned[season] = float(np.mean(others))
    scores, premium_xi = decision_test(rows, learned)
    names = list(scores)
    out += ["## 3. Would a boost have picked better teams?", "",
            ("Best £100m squad, XI and captain each week on the forecast, scored on what "
            "happened. Points a week against no boost (95% margin over weeks)."), "",
            "| Season | " + " | ".join(names[1:]) + " | learned boost |",
            "|---|" + "---:|" * len(names)]
    for season in [*seasons, "all"]:
        weeks = [w for w in scores["none"] if season in ("all", w[0])]
        cells = []
        for name in names[1:]:
            diff = np.array([scores[name][w] - scores["none"][w] for w in weeks])
            cells.append(f"{diff.mean():+.2f} ± {1.96 * diff.std(ddof=1) / np.sqrt(len(diff)):.2f}")
        shown = f"{learned[season]:+.2f}" if season != "all" else ""
        out.append(f"| {season} | " + " | ".join(cells) + f" | {shown} |")
    out += ["", "£12m+ players in the chosen XI, on average: "
            + ", ".join(f"{name} {np.mean(premium_xi[name]):.2f}" for name in names) + ".", ""]

    try:
        current = [r for r in _this_season() if r["forecast"] >= 3.0 and r["p_play"] >= 0.8]
    except httpx.HTTPError as error:
        current = []
        out += [f"This season could not be read ({error}).", ""]
    if current:
        out += ["## 4. This season", ""]
        out += _band_table(current, f"GW{min(r['week'] for r in current)} to "
                                    f"GW{max(r['week'] for r in current)}, published forecasts")
        by_name = defaultdict(list)
        for row in current:
            if row["price"] >= PREMIUM:
                by_name[row["name"]].append(row)
        out += ["| Player | Forecasts | Forecast | Actual | Gap a week |", "|---|---:|---:|---:|---:|"]
        for name, items in sorted(by_name.items()):
            forecast = np.mean([r["forecast"] for r in items])
            actual = np.mean([r["actual"] for r in items])
            out.append(f"| {name} | {len(items)} | {forecast:.2f} | {actual:.2f} | "
                       f"{actual - forecast:+.2f} |")
        out.append("")
    out += ["## Reading (29 Dec 2026)", "",
            ("- The £12m+ sample is two players. Its whole gap comes from Haaland in 2023-24 and "
            "Salah in 2024-25; counted as six player-seasons it is not distinguishable from zero."),
            ("- Price is not the pattern: the next band down, £10m to £12m, scored below its "
            "forecast."),
            ("- Boosting £12m+ forecasts did not pick better teams in any form, and the boost "
            "learned from two seasons lost points in the third."),
            ("- No change made. Haaland is above his forecast again this season, so the table "
            "in section 4 is the thing to watch; a correction for one player is a hunch, and "
            "it would need to win section 3 first."), ""]
    REPORT.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
