"""How much can this week's captain or XI move our league chances?

Plays the coming Gameweek player by player (the engine's own score
simulation) for our published team and for every rival's last fielded team,
then the rest of the season manager by manager, and counts top-three finishes
for each alternative captain and each legal bench-for-starter swap.

Rivals are assumed to field last week's eleven and captain. The run prints how
far that held last time when two Gameweeks of league data are saved.

Usage: .venv/bin/python scripts/research_league_tiebreak.py
Reads data/decisions/2026-27-weekly-current.json and data/analysis/leagues.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from fplagent_data.league_tracker import load_leagues
from fplagent_engine.league_report import SEASON_WEEKS
from fplagent_engine.league_sim import TOP, load_manager_model, places, simulate_rest
from fplagent_engine.score_shape import production_score_shapes
from fplagent_engine.tournament import _simulate_player_outcomes, calibrate_residuals
from fplagent_engine.weekly_actions import _forecast_grid

DECISION = Path("data/decisions/2026-27-weekly-current.json")
FORECAST = Path("data/model/forecasts/2026-27-preseason.parquet")
MINIMUM = {"GK": 1, "DEF": 3, "MID": 2, "FWD": 1}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--simulations", type=int, default=20_000)
    args = parser.parse_args()
    decision = json.loads(DECISION.read_text())
    event = int(decision["decision_event"])
    plan = next(a for a in decision["action_summaries"]
                if a["action_id"] == decision["selected_action_id"])
    receipt = load_leagues()
    if receipt["event"] != event - 1:
        print(f"note: rival teams are from GW{receipt['event']}, the decision is GW{event}")
    me = int(receipt["entry_id"])
    rows = [r for r in pq.read_table(FORECAST).to_pylist() if int(r["event_number"]) == event]
    by_player, meta = _forecast_grid(rows, (event,))
    ids = sorted(by_player)
    column = {element: i for i, element in enumerate(ids)}
    points, _ = _simulate_player_outcomes(
        ids, (event,), by_player, calibrate_residuals(), args.simulations, 20261229,
        score_shapes=production_score_shapes(),
    )
    points = points[:, 0, :].astype(np.float64)
    name = {e: str(meta[e].get("player_name") or e) for e in ids}
    position = {e: str(meta[e]["position"]) for e in ids}
    mean = points.mean(axis=0)

    def team(starters, captain):
        score = points[:, [column[e] for e in starters if e in column]].sum(axis=1)
        return score + (points[:, column[captain]] if captain in column else 0)

    starters = [int(e) for e in plan["starter_player_ids"]]
    bench = [int(e) for e in plan["bench_player_ids"]]
    captain = int(plan["captain_player_id"])
    base = team(starters, captain)
    options = {"plan": base}
    for other in starters:
        if other != captain:
            options[f"captain {name[other]}"] = team(starters, other)
    for sub in bench:
        for out in starters:
            if out == captain:
                continue
            count = {p: sum(position[e] == p for e in starters) for p in MINIMUM}
            count[position[out]] -= 1
            count[position[sub]] += 1
            if all(count[p] >= MINIMUM[p] for p in MINIMUM) and count["GK"] == 1:
                changed = [e for e in starters if e != out] + [sub]
                options[f"start {name[sub]} for {name[out]}"] = team(changed, captain)

    model = load_manager_model().with_week_means({
        key: {int(w): p for w, p in record["weekly_points"].items()}
        for key, record in receipt["managers"].items()
    })
    rival_week = {}
    for key, record in receipt["managers"].items():
        if int(key) == me or not record["picks"]:
            continue
        xi = [p["element"] for p in record["picks"] if p["position"] <= 11]
        cap = next((p["element"] for p in record["picks"] if p["is_captain"]), xi[0])
        rival_week[int(key)] = team(xi, cap)
    spread = np.std([np.std(base - week) for week in rival_week.values()])
    typical = np.mean([np.std(base - week) for week in rival_week.values()])
    print(f"GW{event}: our week against a rival's differs by {typical:.1f} points (sd), "
          f"+/-{spread:.1f} across rivals; the manager model says "
          f"{(2 * model.luck_variance) ** 0.5:.1f}")

    weeks_after = SEASON_WEEKS - event
    results = {label: {"top": [], "win": []} for label in options}
    for league in receipt["leagues"]:
        members = [int(row["entry_id"]) for row in league["members"]]
        index = members.index(me)
        totals, levels, sds, week = [], [], [], []
        for member in members:
            record = receipt["managers"][str(member)]
            level, sd = model.level({int(w): p for w, p in record["weekly_points"].items()})
            totals.append(record["total_points"])
            levels.append(level)
            sds.append(sd)
            week.append(rival_week.get(member, np.zeros(args.simulations)))
        rest = simulate_rest(levels, sds, weeks=weeks_after, model=model,
                             simulations=args.simulations, seed=league["league_id"])
        fixed = np.asarray(totals, dtype=np.float64) + rest + np.stack(week, axis=1)
        for label, mine in options.items():
            final = fixed.copy()
            final[:, index] += mine
            place = places(final, seed=1)[:, index]
            results[label]["top"].append(place <= TOP)
            results[label]["win"].append(place == 1)
    base_top = np.sum(results["plan"]["top"], axis=0)
    base_win = np.sum(results["plan"]["win"], axis=0)
    print(f"plan: expected top-three finishes {base_top.mean():.3f}, wins {base_win.mean():.3f}")
    print(f"{'alternative':<44}{'points':>8}{'top three':>12}{'+/-':>7}{'wins':>9}{'+/-':>7}")
    table = []
    for label, mine in options.items():
        if label == "plan":
            continue
        top = np.sum(results[label]["top"], axis=0) - base_top
        win = np.sum(results[label]["win"], axis=0) - base_win
        root = args.simulations ** 0.5
        table.append((top.mean(), label, mine.mean() - base.mean(), top.std() / root,
                      win.mean(), win.std() / root))
    for top, label, gain, top_se, win, win_se in sorted(table, reverse=True)[:12]:
        print(f"{label:<44}{gain:>+8.2f}{top:>+12.4f}{top_se:>7.4f}{win:>+9.4f}{win_se:>7.4f}")
    _ = mean


if __name__ == "__main__":
    main()
