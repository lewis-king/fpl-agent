"""Where the manager stands in each mini-league, and the chance of a top-three finish.

`update_leagues` reads the leagues once a Gameweek's scores are final and
saves the odds; `league_lines` turns them into the lines sent to the phone.
League and manager names stay in data/analysis (never in git or reports).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fplagent_data.league_tracker import (
    DEFAULT_DIRECTORY,
    fetch_leagues,
    load_leagues,
    new_client,
    public_get,
)

from .league_sim import TOP, ManagerModel, league_chances, load_manager_model

VERSION = "league_odds_v1"
SEASON_WEEKS = 38


def _ordinal(value: int) -> str:
    suffix = "th" if 10 <= value % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(value % 10, "th")
    return f"{value}{suffix}"


def _chance(value: float) -> str:
    if value >= 0.995:
        return "certain"
    if value < 0.005:
        return "under 1%"
    return f"{value:.0%}"


def league_odds(
    receipt: dict[str, Any], *, model: ManagerModel | None = None, simulations: int = 20_000
) -> dict[str, Any]:
    """Win and top-three chances for every league in a tracker receipt."""
    entry_id = int(receipt["entry_id"])
    event = int(receipt["event"])
    weekly = {
        key: {int(week): points for week, points in record["weekly_points"].items()}
        for key, record in receipt["managers"].items()
    }
    model = (model or load_manager_model()).with_week_means(weekly)
    leagues = []
    for league in receipt["leagues"]:
        if len(league["members"]) < 2:
            continue
        row = league_chances(
            league, receipt["managers"], entry_id=entry_id, model=model,
            weeks_left=SEASON_WEEKS - event, simulations=simulations, seed=event,
        )
        leagues.append({"name": league["name"], **row})
    return {"version": VERSION, "entry_id": entry_id, "event": event, "leagues": leagues}


def load_odds(event: int | None = None, *, directory: Path = DEFAULT_DIRECTORY) -> dict | None:
    if event is not None:
        path = directory / f"odds-gw{event:02d}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    files = sorted(directory.glob("odds-gw[0-9][0-9].json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def update_leagues(
    entry_id: int,
    *,
    directory: Path = DEFAULT_DIRECTORY,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any] | None:
    """The odds after the latest Gameweek whose scores are final, reading FPL if they are new."""
    with new_client() as client:
        events = public_get(client, "bootstrap-static/")["events"]
        final = [int(e["id"]) for e in events if e["finished"] and e["data_checked"]]
        if not final:
            return None
        event = max(final)
        saved = load_odds(event, directory=directory)
        if saved is not None and int(saved["entry_id"]) == entry_id:
            return saved
        receipt = load_leagues(event, directory=directory)
        if receipt is None or int(receipt["entry_id"]) != entry_id:
            receipt = fetch_leagues(
                entry_id, event, directory=directory, client=client, progress=progress
            )
    odds = league_odds(receipt)
    path = directory / f"odds-gw{event:02d}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(odds, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)
    return odds


def league_lines(odds: dict[str, Any], previous: dict[str, Any] | None = None) -> list[str]:
    """One line a league: place, gaps, and the chance of a top-three finish."""
    before = {row["league_id"]: row for row in (previous or {}).get("leagues", [])}
    lines = [f"*Your leagues after GW{odds['event']}*"]
    for row in sorted(odds["leagues"], key=lambda r: (-r["top"], r["size"])):
        place = f"{_ordinal(row['rank'])} of {row['size']}"
        if row["rank"] == 1:
            gap = "top"
        elif row["rank"] <= TOP:
            gap = f"{row['gap_to_first']} behind 1st"
        else:
            gap = f"{row['gap_to_top']} behind {_ordinal(TOP)}"
        chance = f"top {TOP} {_chance(row['top'])}, win {_chance(row['win'])}"
        was = before.get(row["league_id"])
        if was is not None and abs(row["top"] - was["top"]) >= 0.01:
            chance += f" (top {TOP} was {_chance(was['top'])})"
        lines.append(f"{row['name']}: {place}, {gap}. Chance: {chance}")
    return lines


def league_message(entry_id: int, *, directory: Path = DEFAULT_DIRECTORY) -> tuple[int, str] | None:
    """(Gameweek, text) for the phone, or None before any Gameweek's scores are final."""
    odds = update_leagues(entry_id, directory=directory)
    if odds is None or not odds["leagues"]:
        return None
    event = int(odds["event"])
    lines = league_lines(odds, load_odds(event - 1, directory=directory))
    lines.append(
        f"Chances come from playing out the last {SEASON_WEEKS - event} Gameweeks 20,000 times "
        "for you and every rival."
    )
    return event, "\n".join(lines)
