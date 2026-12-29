"""The manager's private mini-leagues, read from the public FPL API.

Each run saves, for one Gameweek, every private classic league the manager is
in: the table, and for each rival their weekly scores, chips used, bank and
the squad they fielded. The season simulator and the league-aware choices are
built on this file.

Only public endpoints are read. Rival names and entry ids are other people's
details, so the output stays under data/analysis (never in git or reports).
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIRECTORY = ROOT / "data/analysis/leagues"
API = "https://fantasy.premierleague.com/api/"
VERSION = "league_tracker_v1"
# A league bigger than this is a public or workplace league, where a top-three
# finish is a different contest; the tracker follows friends' leagues.
MAX_LEAGUE_SIZE = 60


def new_client() -> httpx.Client:
    return httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0"}, trust_env=False)


def public_get(
    client: httpx.Client,
    route: str,
    *,
    cache: Path | None = None,
    pause: float = 0.2,
) -> Any:
    """GET a public FPL route. With `cache`, a route already saved is not asked for again."""
    path = None
    if cache is not None:
        name = route.strip("/").replace("/", "_").replace("?", "_").replace("=", "-")
        path = cache / f"{name}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    last: Exception | None = None
    for attempt in range(4):
        try:
            response = client.get(API + route)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            data = response.json()
            time.sleep(pause)
            if path is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data), encoding="utf-8")
            return data
        except (httpx.HTTPError, ValueError) as exc:
            last = exc
            time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"Public FPL request failed: {route}") from last


def league_table(
    client: httpx.Client, league_id: int, *, cache: Path | None = None, max_pages: int = 4
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A league's details and every row of its table (50 rows a page)."""
    rows: list[dict[str, Any]] = []
    league: dict[str, Any] = {}
    for page in range(1, max_pages + 1):
        data = public_get(
            client, f"leagues-classic/{league_id}/standings/?page_standings={page}", cache=cache
        )
        if not data:
            break
        league = data["league"]
        rows.extend(data["standings"]["results"])
        if not data["standings"]["has_next"]:
            break
    return league, rows


def private_leagues(entry: dict[str, Any], *, max_size: int = MAX_LEAGUE_SIZE) -> list[dict]:
    return [
        league
        for league in entry["leagues"]["classic"]
        if league["league_type"] == "x" and 2 <= int(league.get("rank_count") or 0) <= max_size
    ]


def manager_record(
    client: httpx.Client, entry_id: int, event: int, *, cache: Path | None = None
) -> dict[str, Any]:
    history = public_get(client, f"entry/{entry_id}/history/", cache=cache) or {}
    picks = public_get(client, f"entry/{entry_id}/event/{event}/picks/", cache=cache) or {}
    # FPL adds a Gameweek's running score as soon as its deadline passes, so a
    # read during the next Gameweek must stop at the one asked for.
    weeks = [row for row in history.get("current", []) if int(row["event"]) <= event]
    return {
        "entry_id": entry_id,
        # Net of transfer hits, which is what the table counts.
        "weekly_points": {
            int(row["event"]): int(row["points"]) - int(row["event_transfers_cost"])
            for row in weeks
        },
        "total_points": int(weeks[-1]["total_points"]) if weeks else 0,
        "bank": int(weeks[-1]["bank"]) if weeks else None,
        "squad_value": int(weeks[-1]["value"]) if weeks else None,
        "chips_used": [
            {"name": chip["name"], "event": int(chip["event"])}
            for chip in history.get("chips", [])
            if int(chip["event"]) <= event
        ],
        "active_chip": picks.get("active_chip"),
        "picks": [
            {
                "element": int(pick["element"]),
                "position": int(pick["position"]),
                "multiplier": int(pick["multiplier"]),
                "is_captain": bool(pick["is_captain"]),
                "is_vice_captain": bool(pick["is_vice_captain"]),
            }
            for pick in picks.get("picks", [])
        ],
    }


def fetch_leagues(
    entry_id: int,
    event: int,
    *,
    directory: Path = DEFAULT_DIRECTORY,
    client: httpx.Client | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Read every private league of `entry_id` as it stood after `event`, and save it."""
    own_client = client is None
    client = client or new_client()
    try:
        entry = public_get(client, f"entry/{entry_id}/")
        leagues = []
        managers: dict[int, dict[str, Any]] = {}
        for league in private_leagues(entry):
            details, rows = league_table(client, int(league["id"]))
            members = []
            for row in rows:
                rival = int(row["entry"])
                members.append(
                    {
                        "entry_id": rival,
                        "manager": row["player_name"],
                        "team": row["entry_name"],
                        "rank": int(row["rank"]),
                        "total": int(row["total"]),
                    }
                )
                if rival not in managers:
                    if progress:
                        progress(f"League tracker: manager {len(managers) + 1}")
                    managers[rival] = manager_record(client, rival, event)
            leagues.append(
                {
                    "league_id": int(league["id"]),
                    "name": details.get("name", league["name"]),
                    "size": len(members),
                    "members": members,
                }
            )
    finally:
        if own_client:
            client.close()
    receipt = {
        "version": VERSION,
        "entry_id": entry_id,
        "event": event,
        "created_at": datetime.now(UTC).isoformat(),
        "leagues": leagues,
        "managers": {str(key): value for key, value in managers.items()},
    }
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"gw{event:02d}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(receipt, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)
    return receipt


def load_leagues(
    event: int | None = None, *, directory: Path = DEFAULT_DIRECTORY
) -> dict[str, Any] | None:
    """The saved leagues for `event`, or the latest saved Gameweek."""
    if event is not None:
        path = directory / f"gw{event:02d}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    files = sorted(directory.glob("gw[0-9][0-9].json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def latest_finished_event(client: httpx.Client) -> int | None:
    events = public_get(client, "bootstrap-static/")["events"]
    finished = [int(event["id"]) for event in events if event["finished"]]
    return max(finished) if finished else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--entry-id", type=int, required=True)
    parser.add_argument("--event", type=int, help="default: the latest finished Gameweek")
    args = parser.parse_args()
    with new_client() as client:
        event = args.event or latest_finished_event(client)
        if event is None:
            raise SystemExit("No Gameweek has finished yet")
        receipt = fetch_leagues(args.entry_id, event, client=client, progress=print)
    for league in receipt["leagues"]:
        mine = next(row for row in league["members"] if row["entry_id"] == args.entry_id)
        print(f"{league['size']:>3} managers  rank {mine['rank']:>2}  {mine['total']} points")


if __name__ == "__main__":
    main()
