"""Among line-ups level on points, the one that helps the mini-league chances.

The weekly decision stays points-first. Once it has chosen a route and its
eleven, bench order, captain and vice, this module looks at every one-step
change to that line-up (another captain or vice, a bench player for a starter,
another bench order) and keeps those that cost no more than `TOLERANCE`
expected points this Gameweek. For each it plays the Gameweek player by player
for us and for every rival's last fielded team, then the rest of the season
manager by manager (`league_sim`), and counts top-three finishes across the
tracked leagues. A change is made only when its gain is clear of simulation
noise.

`reports/league-odds.md` and `scripts/research_league_tiebreak.py` are the
evidence: risk for its own sake is worth very little, so the tolerance is the
engine's existing bar for "no material difference" and nothing wider.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from itertools import permutations
from typing import Any

import numpy as np

from fplagent_data.league_tracker import load_leagues

from .league_sim import TOP, ManagerModel, load_manager_model, simulate_rest
from .season_state import ChipType, Lineup
from .tournament import _autosub_weights

VERSION = "league_tiebreak_v1"
TOLERANCE = 0.05  # expected points; the same bar as weekly_configuration.MAX_WORLD_LOSS
MIN_Z = 3.0  # about sixty changes are tried, so two standard errors is not enough
SIMULATIONS = 20_000
SEASON_WEEKS = 38
MINIMUM = {"DEF": 3, "MID": 2, "FWD": 1}


def _weights(
    squad: list[int], lineup: Lineup, pattern: int, meta: Mapping[int, Mapping], chip
) -> np.ndarray:
    """How many times each squad player's score counts, for one pattern of who played."""
    candidate = {
        "selected": squad,
        "lineups": {
            "0": {
                "starters": list(lineup.starters),
                "bench_order": list(lineup.bench_order),
                "captain": lineup.captain,
                "vice_captain": lineup.vice_captain,
            }
        },
    }
    weights = _autosub_weights(candidate, 0, pattern, meta).astype(np.int16)
    if chip not in {ChipType.BENCH_BOOST, ChipType.TRIPLE_CAPTAIN}:
        return weights
    plays = [bool(pattern & (1 << i)) for i in range(len(squad))]
    armband = next(
        (p for p in (lineup.captain, lineup.vice_captain) if plays[squad.index(p)]), None
    )
    if chip == ChipType.BENCH_BOOST:
        weights = np.asarray(plays, dtype=np.int16)
        if armband is not None:
            weights[squad.index(armband)] += 1
    elif armband is not None:
        weights[squad.index(armband)] += 1
    return weights


def lineup_scores(
    squad: list[int], lineup: Lineup, points: np.ndarray, played: np.ndarray,
    meta: Mapping[int, Mapping], chip=None,
) -> np.ndarray:
    """The Gameweek score of one line-up in every simulation, with autosubs and the armband.

    `points` and `played` are (simulations, 15) for `squad` in order.
    """
    powers = 1 << np.arange(len(squad), dtype=np.int64)
    patterns = played.astype(np.int64) @ powers
    unique, inverse = np.unique(patterns, return_inverse=True)
    table = np.vstack([_weights(squad, lineup, int(p), meta, chip) for p in unique])
    return (points * table[inverse]).sum(axis=1)


def one_step_changes(
    squad: list[int], lineup: Lineup, meta: Mapping[int, Mapping], chip=None
) -> list[tuple[str, Lineup]]:
    """Every line-up one change away from `lineup`, with a description of the change."""
    name = {p: str(meta[p].get("player_name") or p) for p in squad}
    position = {p: str(meta[p]["position"]) for p in squad}
    starters, bench = list(lineup.starters), list(lineup.bench_order)
    changes: list[tuple[str, Lineup]] = []
    for other in starters:
        if other == lineup.captain:
            continue
        vice = lineup.captain if other == lineup.vice_captain else lineup.vice_captain
        changes.append(
            (f"captain {name[other]} instead of {name[lineup.captain]}",
             Lineup(lineup.starters, lineup.bench_order, other, vice))
        )
    for other in starters:
        if other not in {lineup.captain, lineup.vice_captain}:
            changes.append(
                (f"vice-captain {name[other]} instead of {name[lineup.vice_captain]}",
                 Lineup(lineup.starters, lineup.bench_order, lineup.captain, other))
            )
    if chip == ChipType.BENCH_BOOST:
        return changes  # every player scores, so only the armband matters
    for slot, sub in enumerate(bench):
        if position[sub] == "GK":
            continue
        for out in starters:
            if position[out] == "GK" or out in {lineup.captain, lineup.vice_captain}:
                continue
            count = {p: sum(position[e] == p for e in starters) for p in MINIMUM}
            count[position[out]] -= 1
            count[position[sub]] += 1
            if any(count[p] < MINIMUM[p] for p in MINIMUM):
                continue
            new_bench = list(bench)
            new_bench[slot] = out
            changes.append(
                (f"start {name[sub]} instead of {name[out]}",
                 Lineup(tuple(sorted(e for e in starters if e != out) + [sub]),
                        tuple(new_bench), lineup.captain, lineup.vice_captain))
            )
    outfield_slots = [i for i, p in enumerate(bench) if position[p] != "GK"]
    outfield = [bench[i] for i in outfield_slots]
    for order in permutations(outfield):
        if list(order) == outfield:
            continue
        new_bench = list(bench)
        for slot, player in zip(outfield_slots, order, strict=True):
            new_bench[slot] = player
        changes.append(
            ("bench order " + ", ".join(name[p] for p in order),
             Lineup(lineup.starters, tuple(new_bench), lineup.captain, lineup.vice_captain))
        )
    return changes


class LeagueField:
    """Every tracked league, played out apart from our own score this Gameweek."""

    def __init__(
        self,
        receipt: Mapping[str, Any],
        model: ManagerModel,
        *,
        points: np.ndarray,
        player_ids: list[int],
        weeks_after: int,
        seed: int = 0,
    ) -> None:
        """`points` is (simulations, players) for the decision Gameweek."""
        simulations = len(points)
        me = int(receipt["entry_id"])
        column = {int(p): i for i, p in enumerate(player_ids)}
        weekly = {
            key: {int(w): p for w, p in record["weekly_points"].items()}
            for key, record in receipt["managers"].items()
        }
        model = model.with_week_means(weekly)
        rival_week: dict[int, np.ndarray] = {}
        for key, record in receipt["managers"].items():
            xi = [p["element"] for p in record.get("picks", []) if p["position"] <= 11]
            if int(key) == me or not xi:
                continue
            captain = next((p["element"] for p in record["picks"] if p["is_captain"]), None)
            known = [column[p] for p in xi if p in column]
            week = points[:, known].sum(axis=1).astype(np.float64)
            if captain in column:
                week += points[:, column[captain]]
            rival_week[int(key)] = week
        self.leagues: list[np.ndarray] = []  # each (simulations, rivals): their final totals
        self.mine: list[np.ndarray] = []  # each (simulations,): ours before this Gameweek's score
        self.rivals = len(rival_week)
        for league in receipt["leagues"]:
            members = [int(row["entry_id"]) for row in league["members"]]
            if me not in members or len(members) < 2:
                continue
            totals, levels, sds, week = [], [], [], []
            for member in members:
                level, sd = model.level(weekly[str(member)])
                totals.append(receipt["managers"][str(member)]["total_points"])
                levels.append(level)
                sds.append(sd)
                week.append(rival_week.get(member, np.zeros(simulations)))
            final = (
                np.asarray(totals, dtype=np.float64)
                + simulate_rest(levels, sds, weeks=weeks_after, model=model,
                                simulations=simulations, seed=seed + int(league["league_id"]))
                + np.stack(week, axis=1)
            )
            index = members.index(me)
            self.mine.append(final[:, index])
            self.leagues.append(np.delete(final, index, axis=1))

    def finishes(self, score: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Leagues finished in the top three, and leagues won, in every simulation."""
        top = np.zeros(len(score))
        win = np.zeros(len(score))
        for mine, rivals in zip(self.mine, self.leagues, strict=True):
            ahead = (rivals > (mine + score)[:, None]).sum(axis=1)
            top += ahead < TOP
            win += ahead == 0
        return top, win


def _z(gain: np.ndarray) -> float:
    spread = gain.std(ddof=1)
    return float(gain.mean() / (spread / np.sqrt(len(gain)))) if spread > 0 else 0.0


def choose(
    squad: list[int],
    lineup: Lineup,
    field: LeagueField,
    *,
    points: np.ndarray,
    played: np.ndarray,
    meta: Mapping[int, Mapping],
    chip=None,
    tolerance: float = TOLERANCE,
    min_z: float = MIN_Z,
) -> tuple[Lineup | None, dict[str, Any]]:
    """The line-up to field instead of `lineup`, or None to keep it, with the evidence."""
    base = lineup_scores(squad, lineup, points, played, meta, chip)
    base_top, base_win = field.finishes(base)
    rows = []
    for label, option in one_step_changes(squad, lineup, meta, chip):
        score = lineup_scores(squad, option, points, played, meta, chip)
        top, win = field.finishes(score)
        rows.append(
            {
                "change": label,
                "lineup": option,
                "points": float((score - base).mean()),
                "top": float((top - base_top).mean()),
                "top_z": _z(top - base_top),
                "win": float((win - base_win).mean()),
                "win_z": _z(win - base_win),
            }
        )
    level = [row for row in rows if row["points"] >= -tolerance]
    better = [row for row in level if row["top_z"] >= min_z]
    reason = "top_three"
    if not better:
        better = [row for row in level if row["win_z"] >= min_z and row["top"] >= 0]
        reason = "win"
    chosen = max(better, key=lambda row: (row[reason if reason == "win" else "top"], row["change"]),
                 default=None)
    # What a wider tolerance would have picked: kept to judge the tolerance later.
    unrestricted = max((row for row in rows if row["top_z"] >= min_z),
                       key=lambda row: row["top"], default=None)

    def public(row):
        return None if row is None else {k: v for k, v in row.items() if k != "lineup"}

    evidence = {
        "version": VERSION,
        "status": "changed" if chosen else "kept",
        "tolerance_points": tolerance,
        "minimum_z": min_z,
        "simulations": len(points),
        "rivals": field.rivals,
        "leagues": len(field.leagues),
        "changes_tried": len(rows),
        "changes_level_on_points": len(level),
        "plan_top_three_finishes": float(base_top.mean()),
        "plan_wins": float(base_win.mean()),
        "chosen": public(chosen),
        "chosen_for": reason if chosen else None,
        "best_at_any_points_cost": public(unrestricted),
        "summary": (
            f"League tie-break: {chosen['change']}. It is level on points and raises your "
            f"chance of {'winning a league' if reason == 'win' else 'top-three finishes'}."
            if chosen
            else f"League check: none of {len(rows)} captain, line-up or bench changes "
                 "improves your league chances."
        ),
    }
    return (chosen["lineup"] if chosen else None), evidence


def build_league_tiebreak(
    world: Mapping[str, Any],
    *,
    events: tuple[int, ...],
    simulations: int = SIMULATIONS,
    receipt: Mapping[str, Any] | None = None,
    model: ManagerModel | None = None,
) -> tuple[Callable[[list[int], Lineup, Any], tuple[Lineup | None, dict]] | None, dict[str, Any]]:
    """A tie-break for this decision, or None with the reason when league data is missing.

    `world` is one simulation world of the weekly decision (player_ids, points,
    played, player_meta); the tie-break uses its first `simulations` draws.
    """
    event = events[0]
    receipt = receipt if receipt is not None else load_leagues()
    if receipt is None:
        return None, {"version": VERSION, "status": "no_league_data"}
    if int(receipt["event"]) != event - 1:
        return None, {
            "version": VERSION, "status": "league_data_not_current",
            "league_event": int(receipt["event"]), "decision_event": event,
        }
    try:
        model = model or load_manager_model()
    except (OSError, ValueError) as error:
        return None, {"version": VERSION, "status": "no_league_model", "detail": str(error)}
    count = min(simulations, len(world["points"]))
    points = world["points"][:count, 0, :].astype(np.float64)
    played = world["played"][:count, 0, :]
    ids = [int(p) for p in world["player_ids"]]
    column = {p: i for i, p in enumerate(ids)}
    meta = world["player_meta"]
    field = LeagueField(receipt, model, points=points, player_ids=ids,
                        weeks_after=SEASON_WEEKS - event, seed=event)
    if not field.leagues:
        return None, {"version": VERSION, "status": "no_leagues"}

    def tiebreak(squad: list[int], lineup: Lineup, chip) -> tuple[Lineup | None, dict]:
        columns = [column[p] for p in squad]
        return choose(squad, lineup, field, points=points[:, columns],
                      played=played[:, columns], meta=meta, chip=chip)

    return tiebreak, {"version": VERSION, "status": "ready", "league_event": int(receipt["event"])}
