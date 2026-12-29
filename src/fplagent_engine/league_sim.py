"""Chances of finishing in the top places of a mini-league.

A manager's weekly score is split into what every manager got that week, the
manager's own level, and luck. Only the last two decide a league table, so the
simulator estimates each rival's level from their weeks so far (pulled towards
the average, because a hot run is partly luck), then plays out the remaining
Gameweeks many times by redrawing real weekly luck.

`scripts/research_league_odds.py` checks the quoted chances against what
happened in several hundred real leagues.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .paths import MODEL_DATA

VERSION = "league_sim_v1"
MODEL_FILE = MODEL_DATA / VERSION / "model.json"
TOP = 3
DEFAULT_SIMULATIONS = 20_000


@dataclass(frozen=True)
class ManagerModel:
    """How much of a weekly score is the manager and how much is luck."""

    week_means: dict[int, float]  # the average manager's score each Gameweek
    skill_variance: float  # spread of true levels between managers (points a week, squared)
    luck_variance: float  # week-to-week spread around a manager's own level
    luck: np.ndarray  # real weekly luck, in units of its standard deviation

    def shrink(self, weeks: int) -> float:
        """The share of a manager's average lead over the field that is real."""
        if weeks <= 0:
            return 0.0
        return self.skill_variance / (self.skill_variance + self.luck_variance / weeks)

    def level(self, weekly: Mapping[int, int]) -> tuple[float, float]:
        """A manager's expected weekly lead over the average manager, and its uncertainty."""
        leads = [points - self.week_means[event] for event, points in weekly.items()
                 if event in self.week_means]
        if not leads:
            return 0.0, float(np.sqrt(self.skill_variance))
        share = self.shrink(len(leads))
        return share * float(np.mean(leads)), float(np.sqrt(self.skill_variance * (1 - share)))


    def with_week_means(self, weekly_points: Mapping[Any, Mapping[int, int]]) -> ManagerModel:
        """The same split, with the average weekly score taken from these managers.

        A league table only depends on the differences between its managers, so
        the average of the tracked managers serves as well as the wider one.
        """
        events = sorted({int(event) for weeks in weekly_points.values() for event in weeks})
        means = {
            event: float(np.mean([w[event] for w in weekly_points.values() if event in w]))
            for event in events
        }
        return ManagerModel(means, self.skill_variance, self.luck_variance, self.luck)

    def save(self, path: Path = MODEL_FILE, *, luck_sample: int = 4000) -> None:
        rng = np.random.default_rng(0)
        luck = rng.choice(self.luck, size=min(luck_sample, len(self.luck)), replace=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "version": VERSION,
                    "skill_variance": round(self.skill_variance, 4),
                    "luck_variance": round(self.luck_variance, 4),
                    "luck": [round(float(value), 3) for value in np.sort(luck)],
                }
            )
            + "\n",
            encoding="utf-8",
        )


def load_manager_model(path: Path = MODEL_FILE) -> ManagerModel:
    """The fitted split saved by `scripts/research_league_odds.py`."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("version") != VERSION:
        raise ValueError("League model file has an unsupported version")
    luck = np.asarray(raw["luck"], dtype=np.float64)
    return ManagerModel({}, float(raw["skill_variance"]), float(raw["luck_variance"]),
                        luck / luck.std())


def fit_manager_model(
    weekly_points: Mapping[Any, Mapping[int, int]], *, events: Sequence[int]
) -> ManagerModel:
    """Fit the split from many managers' weekly scores over `events`."""
    wanted = set(events)
    rows = [
        {event: points for event, points in weeks.items() if event in wanted}
        for weeks in weekly_points.values()
    ]
    rows = [row for row in rows if len(row) >= max(3, len(wanted) // 2)]
    if len(rows) < 30:
        raise ValueError("Too few managers to fit the league model")
    week_means = {
        event: float(np.mean([row[event] for row in rows if event in row])) for event in wanted
    }
    means, within, luck = [], [], []
    for row in rows:
        leads = np.array([points - week_means[event] for event, points in row.items()])
        means.append(leads.mean())
        within.append(leads.var(ddof=1))
        luck.extend(leads - leads.mean())
    luck_variance = float(np.mean(within))
    average_weeks = float(np.mean([len(row) for row in rows]))
    skill_variance = max(float(np.var(means, ddof=1)) - luck_variance / average_weeks, 0.25)
    luck_array = np.asarray(luck, dtype=np.float64)
    return ManagerModel(
        week_means=week_means,
        skill_variance=skill_variance,
        luck_variance=luck_variance,
        luck=luck_array / luck_array.std(),
    )


def simulate_rest(
    levels: Sequence[float],
    level_sds: Sequence[float],
    *,
    weeks: int,
    model: ManagerModel,
    simulations: int = DEFAULT_SIMULATIONS,
    seed: int = 0,
    extra_mean: Sequence[float] | None = None,
    extra_sd: Sequence[float] | None = None,
) -> np.ndarray:
    """Points each manager gains on the average manager over `weeks`, in every simulation.

    `extra_mean` and `extra_sd` change one manager's weekly expectation and add
    luck of their own, which is how a riskier strategy is tried out.
    """
    rng = np.random.default_rng(seed)
    count = len(levels)
    level = rng.normal(np.asarray(levels), np.asarray(level_sds), size=(simulations, count))
    if extra_mean is not None:
        level = level + np.asarray(extra_mean)
    luck_sd = np.sqrt(model.luck_variance)
    gained = level * weeks
    for _ in range(weeks):
        gained += luck_sd * rng.choice(model.luck, size=(simulations, count))
    if extra_sd is not None and weeks:
        gained += rng.normal(size=(simulations, count)) * np.asarray(extra_sd) * np.sqrt(weeks)
    return gained


def places(final: np.ndarray, *, seed: int = 0) -> np.ndarray:
    """Finishing places (1 = winner) from final totals; ties are settled at random."""
    rng = np.random.default_rng(seed)
    # A tiny nudge that never reorders unequal totals.
    final = final + rng.uniform(0, 1e-6, size=final.shape)
    order = np.argsort(-final, axis=1)
    result = np.empty_like(order)
    result[np.arange(len(final))[:, None], order] = np.arange(1, final.shape[1] + 1)
    return result


def simulate_league(
    totals: Sequence[float],
    levels: Sequence[float],
    level_sds: Sequence[float],
    *,
    weeks_left: int,
    model: ManagerModel,
    simulations: int = DEFAULT_SIMULATIONS,
    seed: int = 0,
    extra_mean: Sequence[float] | None = None,
    extra_sd: Sequence[float] | None = None,
) -> np.ndarray:
    """Final places (1 = winner) for every manager in every simulation."""
    gained = simulate_rest(
        levels, level_sds, weeks=weeks_left, model=model, simulations=simulations, seed=seed,
        extra_mean=extra_mean, extra_sd=extra_sd,
    )
    return places(np.asarray(totals, dtype=np.float64) + gained, seed=seed + 1)


def league_chances(
    league: Mapping[str, Any],
    managers: Mapping[str, Mapping[str, Any]],
    *,
    entry_id: int,
    model: ManagerModel,
    weeks_left: int,
    top: int = TOP,
    simulations: int = DEFAULT_SIMULATIONS,
    seed: int = 0,
    my_extra_mean: float = 0.0,
    my_extra_sd: float = 0.0,
) -> dict[str, Any]:
    """Our chance of winning and of a top-`top` finish in one tracked league."""
    members = [int(row["entry_id"]) for row in league["members"]]
    index = members.index(entry_id)
    totals, levels, sds = [], [], []
    for member in members:
        record = managers[str(member)]
        weekly = {int(event): points for event, points in record["weekly_points"].items()}
        level, sd = model.level(weekly)
        totals.append(record["total_points"])
        levels.append(level)
        sds.append(sd)
    extra_mean = np.zeros(len(members))
    extra_sd = np.zeros(len(members))
    extra_mean[index] = my_extra_mean
    extra_sd[index] = my_extra_sd
    places = simulate_league(
        totals, levels, sds, weeks_left=weeks_left, model=model, simulations=simulations,
        seed=seed, extra_mean=extra_mean, extra_sd=extra_sd,
    )
    mine = places[:, index]
    ranked = sorted(totals, reverse=True)
    return {
        "league_id": league["league_id"],
        "size": len(members),
        "rank": 1 + sum(total > totals[index] for total in totals),
        "points": totals[index],
        "gap_to_first": ranked[0] - totals[index],
        "gap_to_top": (ranked[top - 1] - totals[index]) if len(ranked) >= top else 0,
        "win": float((mine == 1).mean()),
        "top": float((mine <= top).mean()),
        "expected_place": float(mine.mean()),
        "my_level": levels[index],
    }
