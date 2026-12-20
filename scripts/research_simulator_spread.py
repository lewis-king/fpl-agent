"""Are the simulated odds honest?

The weekly decision quotes a "chance of beating" figure and gates paid
transfers on it. Those odds come from simulated worlds. This script checks two
ways of drawing a player's score in those worlds against what happened in the
two most recent finished seasons, each calibrated only on earlier seasons:

- additive: forecast plus scaled residuals (the method used until Dec 2026)
- shapes:   score distributions of players with a similar forecast, tilted to
            the exact mean, with the same shared team movement

It reports blank and haul rates by forecast, how often a quoted
"A outscores B" chance came true, and how often an eleven's total landed in
its simulated 50% and 80% ranges.

Usage: PYTHONPATH=src .venv/bin/python scripts/research_simulator_spread.py
Research only: nothing here is loaded by normal forecasts.
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from fplagent_engine.score_shape import fit_banded_shapes
from fplagent_engine.tournament import (
    HISTORICAL_FIXTURES,
    _load_residual_rows,
    _simulate_player_outcomes,
    calibrate_residuals,
)

OUTPUT = Path("data/model/simulator_spread_v1/results.json")
TEST_SEASONS = ("2024-25", "2025-26")
SIMULATIONS = 4000
POOL = 120  # best forecasts each week
ELEVENS = 40
PAIRS = 400
SEED = 11
FORECAST_BANDS = ((2.5, 3.5), (3.5, 4.5), (4.5, 5.5), (5.5, 30.0))
ODDS_BANDS = ((0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01))


def _week(rows, fixtures, calibration, shapes, rng):
    rows = sorted(rows, key=lambda r: -r["expected_points"])[:POOL]
    ids = [int(r["element"]) for r in rows]
    by_player = {
        int(r["element"]): {
            1: {
                "p_play": float(np.clip(r["p_play"], 0.0, 1.0)),
                "position": r["position"],
                "team_id": int(r["team_id"]),
                "fixture_count": 1,
                "conditional_points_if_playing": r["expected_points"] / max(r["p_play"], 0.05),
            }
        }
        for r in rows
    }
    actual = np.array([r["target_points"] for r in rows], dtype=float)
    appeared = np.array([r["target_minutes"] > 0 for r in rows])
    conditional = np.array([by_player[i][1]["conditional_points_if_playing"] for i in ids])
    outfield = np.array([r["position"] != "GK" for r in rows])
    keepers = np.flatnonzero(~outfield)
    out = {}
    seed = int(rng.integers(1, 2**31))
    elevens = [
        np.concatenate([rng.choice(keepers, 1), rng.choice(np.flatnonzero(outfield), 10, False)])
        for _ in range(ELEVENS)
    ] if len(keepers) else []
    pairs = rng.choice(len(ids), (PAIRS, 2))
    pairs = pairs[pairs[:, 0] != pairs[:, 1]]
    for name, kwargs in (("additive", {}), ("shapes", {"score_shapes": shapes})):
        points, played = _simulate_player_outcomes(
            ids, (1,), by_player, calibration, SIMULATIONS, seed,
            fixture_map={1: fixtures}, **kwargs,
        )
        points, played = points[:, 0, :].astype(float), played[:, 0, :]
        record = {"bands": [], "pairs": [], "elevens": []}
        for index in np.flatnonzero(appeared & outfield):
            scores = points[played[:, index], index]
            if len(scores) < 200:
                continue
            record["bands"].append((
                conditional[index], float((scores <= 2).mean()), float((scores >= 10).mean()),
                float(actual[index] <= 2), float(actual[index] >= 10),
            ))
        for a, b in pairs:
            wins = float((points[:, a] > points[:, b]).mean())
            ties = float((points[:, a] == points[:, b]).mean())
            if actual[a] == actual[b] or wins + ties >= 1 or ties >= 1:
                continue
            chance = wins / (1 - ties)
            hit = float(actual[a] > actual[b])
            record["pairs"].append((chance, hit) if chance >= 0.5 else (1 - chance, 1 - hit))
        for eleven in elevens:
            totals = points[:, eleven].sum(axis=1)
            total = actual[eleven].sum()
            low50, high50, low80, high80 = np.quantile(totals, [0.25, 0.75, 0.1, 0.9])
            record["elevens"].append((
                float(low50 <= total <= high50), float(low80 <= total <= high80),
                float(totals.std()), float(total - totals.mean()),
            ))
        out[name] = record
    return out


def main() -> None:
    rows = [r for r in _load_residual_rows() if r["fixture_count"] == 1]
    all_fixtures = pq.read_table(
        HISTORICAL_FIXTURES, columns=["season", "event", "team_h", "team_a"]
    ).to_pylist()
    rng = np.random.default_rng(SEED)
    collected = {name: defaultdict(list) for name in ("additive", "shapes")}
    for season in TEST_SEASONS:
        training = [r for r in rows if r["season"] < season]
        calibration = calibrate_residuals(
            rows=training, fixture_rows=[f for f in all_fixtures if f["season"] < season]
        )
        shapes = fit_banded_shapes(training, before_season=season)["positions"]
        weeks = defaultdict(list)
        for r in rows:
            if r["season"] == season:
                weeks[int(r["event_number"])].append(r)
        for event, week_rows in sorted(weeks.items()):
            fixtures = [
                (int(f["team_h"]), int(f["team_a"]))
                for f in all_fixtures
                if f["season"] == season and f["event"] == event
            ]
            teams = {t for f in fixtures for t in f}
            week_rows = [r for r in week_rows if int(r["team_id"]) in teams]
            if len(week_rows) < POOL:
                continue
            for name, record in _week(week_rows, fixtures, calibration, shapes, rng).items():
                for key, values in record.items():
                    collected[name][key].extend(values)
        print(season, "done", flush=True)
    result = {"seasons": TEST_SEASONS, "simulations": SIMULATIONS, "methods": {}}
    for name, record in collected.items():
        bands = np.array(record["bands"])
        pairs = np.array(record["pairs"])
        elevens = np.array(record["elevens"])
        method = {"forecast_bands": [], "odds_bands": []}
        for low, high in FORECAST_BANDS:
            pick = bands[(bands[:, 0] >= low) & (bands[:, 0] < high)]
            method["forecast_bands"].append({
                "forecast": [low, high], "players": len(pick),
                "blank_simulated": float(pick[:, 1].mean()), "blank_actual": float(pick[:, 3].mean()),
                "haul_simulated": float(pick[:, 2].mean()), "haul_actual": float(pick[:, 4].mean()),
            })
        for low, high in ODDS_BANDS:
            pick = pairs[(pairs[:, 0] >= low) & (pairs[:, 0] < high)]
            if len(pick):
                method["odds_bands"].append({
                    "quoted": [low, high], "pairs": len(pick),
                    "quoted_mean": float(pick[:, 0].mean()), "came_true": float(pick[:, 1].mean()),
                })
        method["elevens"] = {
            "count": len(elevens),
            "inside_50_range": float(elevens[:, 0].mean()),
            "inside_80_range": float(elevens[:, 1].mean()),
            "simulated_sd": float(elevens[:, 2].mean()),
            "actual_error_sd": float(elevens[:, 3].std()),
        }
        result["methods"][name] = method
        print(f"\n{name}")
        for band in method["forecast_bands"]:
            print(
                f"  forecast {band['forecast'][0]:.1f}-{band['forecast'][1]:.1f} n={band['players']:5d}"
                f"  blank sim {band['blank_simulated']:.0%} actual {band['blank_actual']:.0%}"
                f"  haul sim {band['haul_simulated']:.0%} actual {band['haul_actual']:.0%}"
            )
        for band in method["odds_bands"]:
            print(
                f"  quoted {band['quoted_mean']:.0%} (n={band['pairs']:5d})"
                f" came true {band['came_true']:.0%}"
            )
        print(f"  elevens: {method['elevens']}")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
