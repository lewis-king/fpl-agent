"""Should the weekly XI trust the forecast's week-to-week swings?

Written after GW16 2026-27, when Barnes scored 18 on the bench a fortnight
after being bought. Three questions, each answered on the three held-out
seasons in the rolling backtest (every forecast made before its match):

1. Calibration: when the forecast moves a player away from his own recent
   level (fixture, form), does the result move as far?
2. Decision value: picking the XI from plausible 15-man squads, does damping
   those swings, or ignoring them, score more points than following them?
3. Position bias: do per-position corrections fitted on earlier seasons
   improve the XI in the next one?

Usage: PYTHONPATH=src .venv/bin/python scripts/research_lineup_swing.py
Research only: nothing here is loaded by normal forecasts.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import duckdb
import numpy as np

BACKTEST = Path("data/model/forecasts/rolling-backtest.parquet")
POOL = {"GK": 6, "DEF": 20, "MID": 20, "FWD": 12}  # best players by recent forecast
QUOTA = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
FORMATIONS = [
    (d, m, f) for d in (3, 4, 5) for m in (2, 3, 4, 5) for f in (1, 2, 3) if d + m + f == 10
]
SWING_WEIGHTS = (0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5)
SQUADS_PER_WEEK = 60
MIN_HISTORY = 5  # earlier forecasts needed for a player's own level
SEED = 7


def _rows():
    return duckdb.sql(f"""
        WITH b AS (
            SELECT *, avg(expected_points) OVER w AS level, count(*) OVER w AS n_prev,
                   avg(target_points) OVER w AS recent_points,
                   avg(target_points) OVER w3 AS last3, count(*) OVER w3 AS n3
            FROM '{BACKTEST}'
            WINDOW w AS (PARTITION BY season, element ORDER BY event_number
                         ROWS BETWEEN 8 PRECEDING AND 1 PRECEDING),
                   w3 AS (PARTITION BY season, element ORDER BY event_number
                          ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING)
        )
        SELECT season, event_number, position, target_points, expected_points, level,
               recent_points, last3, n3, p_play
        FROM b WHERE n_prev >= {MIN_HISTORY}
    """).fetchall()


def _clustered_ols(columns, y, groups):
    """Coefficients and 95% half-widths, errors clustered by Gameweek."""
    x = np.column_stack([np.ones(len(y)), *columns])
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    residual = y - x @ beta
    bread = np.linalg.inv(x.T @ x)
    meat = np.zeros((x.shape[1], x.shape[1]))
    for group in np.unique(groups):
        score = x[groups == group].T @ residual[groups == group]
        meat += np.outer(score, score)
    return beta, 1.96 * np.sqrt(np.diag(bread @ meat @ bread))


def calibration(rows) -> dict:
    """Likely starters only (forecast >= 3, plays >= 80%)."""
    keep = [r for r in rows if r[4] >= 3.0 and r[9] >= 0.8 and r[8] == 3]
    y = np.array([r[3] for r in keep], float)
    forecast = np.array([r[4] for r in keep], float)
    level = np.array([r[5] for r in keep], float)
    last3 = np.array([r[7] for r in keep], float)
    weeks = np.array([f"{r[0]}-{r[1]}" for r in keep])
    swing = forecast - level
    slope, slope_ci = _clustered_ols([forecast], y, weeks)
    parts, parts_ci = _clustered_ols([level, swing], y, weeks)
    form, form_ci = _clustered_ols([forecast, last3], y, weeks)
    cold, hot = np.quantile(last3, [0.25, 0.75])

    def bucket(mask):
        return {"rows": int(mask.sum()), "forecast": float(forecast[mask].mean()),
                "actual": float(y[mask].mean())}

    return {
        "rows": len(keep),
        "actual_on_forecast_slope": [float(slope[1]), float(slope_ci[1])],
        "actual_on_own_level": [float(parts[1]), float(parts_ci[1])],
        "actual_on_weekly_swing": [float(parts[2]), float(parts_ci[2])],
        "extra_weight_on_last3_points": [float(form[2]), float(form_ci[2])],
        "cold_last3": bucket(last3 <= cold),
        "hot_last3": bucket(last3 >= hot),
    }


def _pools(rows):
    weeks = defaultdict(list)
    for row in rows:
        weeks[(row[0], row[1])].append(row)
    pools = {}
    for key, players in weeks.items():
        pool = {
            position: sorted((r for r in players if r[2] == position and r[9] >= 0.8),
                             key=lambda r: -r[5])[:size]
            for position, size in POOL.items()
        }
        if all(len(pool[p]) > QUOTA[p] for p in QUOTA):
            pools[key] = pool
    return pools


def _xi(squad, score):
    """Points of the XI (captain doubled) picked on ``score``; bench total and best."""
    ranked = {p: sorted(players, key=lambda r: -score(r)) for p, players in squad.items()}
    best = None
    for d, m, f in FORMATIONS:
        pick = ranked["GK"][:1] + ranked["DEF"][:d] + ranked["MID"][:m] + ranked["FWD"][:f]
        total = sum(score(r) for r in pick)
        if best is None or total > best[0]:
            best = (total, pick)
    pick = best[1]
    chosen = {id(r) for r in pick}
    bench = [r[3] for players in squad.values() for r in players if id(r) not in chosen]
    captain = max(pick, key=score)
    return sum(r[3] for r in pick) + captain[3], sum(bench), max(bench)


def _weekly_ci(values, weeks, rng):
    means = np.array([values[weeks == w].mean() for w in np.unique(weeks)])
    boot = [rng.choice(means, len(means)).mean() for _ in range(2000)]
    return [float(means.mean()), float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))]


def lineup_value(pools) -> dict:
    rng = np.random.default_rng(SEED)
    scores = {k: [] for k in SWING_WEIGHTS}
    recent, hindsight, bench_total, bench_best, weeks = [], [], [], [], []
    for key, pool in sorted(pools.items()):
        for _ in range(SQUADS_PER_WEEK):
            squad = {p: [pool[p][i] for i in rng.choice(len(pool[p]), QUOTA[p], replace=False)]
                     for p in QUOTA}
            for k in SWING_WEIGHTS:
                points, bench, best = _xi(squad, lambda r, k=k: r[5] + k * (r[4] - r[5]))
                scores[k].append(points)
                if k == 1.0:
                    bench_total.append(bench)
                    bench_best.append(best)
            recent.append(_xi(squad, lambda r: r[6])[0])
            hindsight.append(_xi(squad, lambda r: r[3])[0])
            weeks.append(f"{key[0]}-{key[1]}")
    weeks = np.array(weeks)
    model = np.array(scores[1.0], float)
    bench_best = np.array(bench_best)
    return {
        "weeks": len(np.unique(weeks)),
        "squad_weeks": len(weeks),
        "model_xi_points_per_week": float(model.mean()),
        "gain_over_model_by_swing_weight": {
            str(k): _weekly_ci(np.array(v, float) - model, weeks, rng) for k, v in scores.items()
        },
        "xi_by_recent_points_gain_over_model": _weekly_ci(np.array(recent, float) - model, weeks, rng),
        "hindsight_xi_gain_over_model": _weekly_ci(np.array(hindsight, float) - model, weeks, rng),
        "bench_points_per_week": float(np.mean(bench_total)),
        "weeks_a_benched_player_scores_10_plus": float((bench_best >= 10).mean()),
        "weeks_a_benched_player_scores_15_plus": float((bench_best >= 15).mean()),
    }


def position_offsets(pools) -> dict:
    """Fit a per-position correction on earlier seasons; score the XI in the next."""
    rng = np.random.default_rng(SEED + 4)
    seasons = sorted({key[0] for key in pools})
    residual = {s: {p: [] for p in QUOTA} for s in seasons}
    for (season, _), pool in pools.items():
        for position, players in pool.items():
            residual[season][position] += [r[3] - r[4] for r in players]
    out = {"actual_minus_forecast_by_season": {
        s: {p: float(np.mean(v)) for p, v in residual[s].items()} for s in seasons
    }, "out_of_sample": {}}
    for index, season in enumerate(seasons[1:], 1):
        offset = {
            p: float(np.mean([v for s in seasons[:index] for v in residual[s][p]]))
            for p in QUOTA
        }
        gains, weeks = [], []
        for key, pool in sorted(pools.items()):
            if key[0] != season:
                continue
            for _ in range(80):
                squad = {p: [pool[p][i] for i in rng.choice(len(pool[p]), QUOTA[p], replace=False)]
                         for p in QUOTA}
                corrected = _xi(squad, lambda r, offset=offset: r[4] + offset[r[2]])[0]
                gains.append(corrected - _xi(squad, lambda r: r[4])[0])
                weeks.append(key[1])
        out["out_of_sample"][season] = {
            "offsets": offset,
            "xi_gain_per_week": _weekly_ci(np.array(gains, float), np.array(weeks), rng),
        }
    return out


def run(output: Path) -> dict:
    rows = _rows()
    pools = _pools(rows)
    result = {
        "version": "lineup_swing_v1",
        "decision_authority": False,
        "definition": {
            "source": str(BACKTEST),
            "own_level": "mean of the player's previous 8 forecasts that season (5 needed)",
            "weekly_swing": "this week's forecast minus own level",
            "squads": f"{SQUADS_PER_WEEK} random 2-5-5-3 squads a week from the best "
                      f"{POOL} by own level, all likely to play",
            "intervals": "95%, Gameweeks resampled",
        },
        "calibration": calibration(rows),
        "lineup_value": lineup_value(pools),
        "position_offsets": position_offsets(pools),
        "limitations": [
            "The backtest model predates the 2026-27 production model.",
            "Random squads ignore price and club limits.",
            "Only the starting XI and captain are scored; autosubs are not replayed.",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=Path("data/model/lineup_swing_v1/results.json"))
    print(json.dumps(run(parser.parse_args().output), indent=2))
