"""Does knowing about cup and European matches improve the forecasts?

Production measures a club's rest from league matches only. This test adds
rest and congestion measured across every competition (ESPN match dates) and
compares it with the incumbent on three held-out seasons, each trained on the
seasons before it. Both arms share seeds and tree settings; only the inputs
to the minutes and points models change.

Usage: PYTHONPATH=src .venv/bin/python scripts/research_all_competition_rest.py
Research only: nothing here is loaded by normal forecasts.
"""

import argparse
import bisect
import json
from pathlib import Path

import duckdb
import numpy as np
import pyarrow.parquet as pq

from fplagent_data.all_competitions import OUTPUT as MATCHES
from fplagent_data.database import DATABASE
from fplagent_engine.acceleration import xgboost_infer
from fplagent_engine.features import TRAINING_FEATURES
from fplagent_engine.models import (
    SEEDS,
    TOP_K,
    _classifier,
    _matrix,
    _mean_top_k_points,
    _numeric,
    _regressor,
    _strings,
    require_cuda,
)

TEST_SEASONS = ("2023-24", "2024-25", "2025-26")
POSITIONS = ("GK", "DEF", "MID", "FWD")
ESTIMATORS = 250
CAP_DAYS = 14.0
NEW_FEATURES = (
    "all_days_since_match", "all_matches_14d", "all_days_to_next_match",
    "all_last_match_not_league", "opponent_all_days_since_match",
)


def rest_features(times, competitions, kickoff):
    """Rest and congestion around one league kickoff, from a club's sorted match times."""
    i = bisect.bisect_left(times, kickoff - 0.2)  # before this match (days)
    j = bisect.bisect_right(times, kickoff + 0.2)
    since = min(kickoff - times[i - 1], CAP_DAYS) if i else np.nan
    recent = sum(1 for t in times[max(0, i - 8):i] if kickoff - t <= 14.0)
    to_next = min(times[j] - kickoff, CAP_DAYS) if j < len(times) else np.nan
    not_league = float(competitions[i - 1] != "eng.1") if i else np.nan
    return since, float(recent), to_next, not_league


def congestion_columns(seasons, team_ids, events):
    """NEW_FEATURES for every training row, NaN where a club or fixture is unknown."""
    con = duckdb.connect(str(DATABASE), read_only=True)
    fixtures = con.sql("""
        SELECT f.season, f.event, f.team_h, f.team_a, h.name, a.name,
               epoch(try_cast(f.kickoff_time AS TIMESTAMPTZ)) / 86400.0
        FROM vaastav_fixtures f
        JOIN vaastav_teams h ON f.season = h.season AND f.team_h = h.id
        JOIN vaastav_teams a ON f.season = a.season AND f.team_a = a.id
        WHERE f.event IS NOT NULL AND f.kickoff_time IS NOT NULL
        ORDER BY f.kickoff_time
    """).fetchall()
    matches = duckdb.sql(f"""
        SELECT team_name, epoch(kickoff_time) / 86400.0, competition
        FROM '{MATCHES}' ORDER BY team_name, kickoff_time
    """).fetchall()
    by_club: dict[str, tuple[list[float], list[str]]] = {}
    for name, day, competition in matches:
        times, competitions = by_club.setdefault(name, ([], []))
        times.append(day)
        competitions.append(competition)
    first: dict[tuple[str, int, int], tuple] = {}
    for season, event, home, away, home_name, away_name, day in fixtures:
        for team, name, other in ((home, home_name, away_name), (away, away_name, home_name)):
            key = (season, int(event), int(team))
            if key in first or name not in by_club or other not in by_club:
                continue
            own = rest_features(*by_club[name], day)
            opponent = rest_features(*by_club[other], day)
            first[key] = (*own, opponent[0])
    out = np.full((len(seasons), len(NEW_FEATURES)), np.nan, dtype=np.float32)
    for row, key in enumerate(zip(seasons, events, team_ids, strict=True)):
        values = first.get((str(key[0]), int(key[1]), int(key[2])))
        if values is not None:
            out[row] = values
    return out


def run(output: Path) -> dict:
    require_cuda()
    table = pq.read_table(TRAINING_FEATURES)
    seasons = _strings(table, "season")
    positions = _strings(table, "position")
    events = _numeric(table, "event_number").astype(np.int16)
    team_ids = _numeric(table, "team_id").astype(np.int64)
    points = _numeric(table, "target_points")
    minutes = _numeric(table, "target_minutes")
    classes = _numeric(table, "minutes_class").astype(np.int32)
    base = _matrix(table)
    extra = congestion_columns(seasons, team_ids, events)
    coverage = float(np.isfinite(extra[:, 0]).mean())
    arms = {"incumbent_league_rest": base, "all_competition_rest": np.column_stack([base, extra])}
    forecast = {name: np.full(len(points), np.nan) for name in arms}
    start = {name: np.full(len(points), np.nan) for name in arms}
    for season in TEST_SEASONS:
        for position in POSITIONS:
            train = (seasons < season) & (positions == position)
            test = (seasons == season) & (positions == position)
            played = train & (minutes > 0)
            for name, matrix in arms.items():
                probability = np.zeros(int(test.sum()))
                conditional = np.zeros(int(test.sum()))
                for seed in SEEDS:
                    model = _classifier(seed, ESTIMATORS, early_stopping=False)
                    model.fit(matrix[train], classes[train], verbose=False)
                    probability += xgboost_infer(
                        model, matrix[test], method="predict_proba"
                    )[:, 1:].sum(axis=1) / len(SEEDS)
                    model = _regressor(seed, ESTIMATORS, early_stopping=False)
                    model.fit(matrix[played], points[played], verbose=False)
                    conditional += xgboost_infer(model, matrix[test]) / len(SEEDS)
                start[name][test] = probability
                forecast[name][test] = probability * conditional
            print(f"{season} {position}: {int(test.sum())} test rows", flush=True)

    tested = np.isin(seasons, TEST_SEASONS)
    appeared = (minutes > 0).astype(float)
    likely = tested & (forecast["incumbent_league_rest"] >= 2.5)
    # Where the new inputs could matter: a non-league match in the four days before.
    midweek = tested & (extra[:, 3] == 1.0) & (extra[:, 0] <= 4.0)
    shape = {"GK": 1, "DEF": 4, "MID": 4, "FWD": 2}

    def summary(name, mask):
        predicted = forecast[name]
        return {
            "rows": int(mask.sum()),
            "points_mae": float(np.mean(np.abs(points[mask] - predicted[mask]))),
            "points_bias_actual_minus_forecast": float(np.mean(points[mask] - predicted[mask])),
            "appearance_brier": float(np.mean((appeared[mask] - start[name][mask]) ** 2)),
        }

    def weekly_points(name, mask, sizes):
        return float(sum(
            _mean_top_k_points(events[m], points[m], forecast[name][m], k) * k
            for p, k in sizes.items()
            for m in [mask & (positions == p)]
        ))

    result = {
        "version": "all_competition_rest_v1",
        "decision_authority": False,
        "definition": {
            "test_seasons": list(TEST_SEASONS),
            "train": "every season before the test season",
            "new_features": list(NEW_FEATURES),
            "estimators": ESTIMATORS,
            "seeds": list(SEEDS),
            "rows_with_all_competition_dates": coverage,
        },
        "arms": {
            name: {
                "all_rows": summary(name, tested),
                "likely_starters": summary(name, likely),
                "after_midweek_cup_or_europe": summary(name, midweek),
                "likely_starters_after_midweek": summary(name, likely & midweek),
                "by_season": {
                    season: {
                        **summary(name, seasons == season),
                        "xi_shape_points_per_week": weekly_points(name, seasons == season, shape),
                        "top_k_points_per_week": weekly_points(name, seasons == season, TOP_K),
                    }
                    for season in TEST_SEASONS
                },
            }
            for name in arms
        },
        "limitations": [
            "Picks are the best forecasts by position each week; price and club limits are ignored.",
            ("Days to the next match use the final schedule, so cup replays and late moves "
             "are known slightly earlier here than they were at the time."),
            "Three test seasons; small differences are within season-to-season noise.",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=Path("data/model/all_competition_rest_v1/results.json"))
    out = run(parser.parse_args().output)
    print(f"dates found for {out['definition']['rows_with_all_competition_dates']:.1%} of rows")
    for name, arm in out["arms"].items():
        print(f"\n{name}")
        for key in ("all_rows", "likely_starters", "after_midweek_cup_or_europe",
                    "likely_starters_after_midweek"):
            row = arm[key]
            print(f"  {key:<32} n={row['rows']:>6} MAE {row['points_mae']:.4f} "
                  f"bias {row['points_bias_actual_minus_forecast']:+.3f} "
                  f"Brier {row['appearance_brier']:.4f}")
        for season, row in arm["by_season"].items():
            print(f"  {season}: XI/wk {row['xi_shape_points_per_week']:.2f} "
                  f"top-k/wk {row['top_k_points_per_week']:.2f} MAE {row['points_mae']:.4f}")
