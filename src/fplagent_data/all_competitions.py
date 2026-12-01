"""Match dates in every competition for clubs that play in the Premier League.

The points model sees rest days between league matches only, so a club that
played in Europe or a domestic cup in midweek looks rested. This module reads
ESPN's public scoreboard, one request per competition and calendar year, and
saves one row per club per match with the kickoff time.

Only public endpoints are read. No account data is sent.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa

from .arrow import write_table
from .paths import PROCESSED, RAW, ensure_layout

API = "https://site.api.espn.com/apis/site/v2/sports/soccer"
RAW_ROOT = RAW / "supporting" / "espn" / "scoreboards"
OUTPUT = PROCESSED / "supporting" / "espn" / "all_competition_matches.parquet"
FIRST_YEAR = 2018
# The league is fetched too: it proves the club-name mapping against FPL's own
# fixture list and keeps one source for every rest-day calculation.
COMPETITIONS = (
    "eng.1", "eng.fa", "eng.league_cup", "eng.charity",
    "uefa.champions", "uefa.europa", "uefa.europa.conf", "uefa.super_cup",
    "uefa.champions_qual", "uefa.europa_qual", "uefa.europa.conf_qual",
    "fifa.cwc",
)
# ESPN display name -> FPL team name. Clubs absent from this map are ignored.
CLUBS = {
    "Arsenal": "Arsenal", "Aston Villa": "Aston Villa", "AFC Bournemouth": "Bournemouth",
    "Brentford": "Brentford", "Brighton & Hove Albion": "Brighton", "Burnley": "Burnley",
    "Cardiff City": "Cardiff", "Chelsea": "Chelsea", "Coventry City": "Coventry",
    "Crystal Palace": "Crystal Palace", "Everton": "Everton", "Fulham": "Fulham",
    "Huddersfield Town": "Huddersfield", "Hull City": "Hull", "Ipswich Town": "Ipswich",
    "Leeds United": "Leeds", "Leicester City": "Leicester", "Liverpool": "Liverpool",
    "Luton Town": "Luton", "Manchester City": "Man City", "Manchester United": "Man Utd",
    "Newcastle United": "Newcastle", "Norwich City": "Norwich",
    "Nottingham Forest": "Nott'm Forest", "Sheffield United": "Sheffield Utd",
    "Southampton": "Southampton", "Sunderland": "Sunderland",
    "Tottenham Hotspur": "Spurs", "Watford": "Watford",
    "West Bromwich Albion": "West Brom", "West Ham United": "West Ham",
    "Wolverhampton Wanderers": "Wolves",
}
SCHEMA = pa.schema([
    ("team_name", pa.string()),
    ("competition", pa.string()),
    ("kickoff_time", pa.timestamp("us", tz="UTC")),
    ("opponent_name", pa.string()),
    ("home", pa.bool_()),
    ("status", pa.string()),
    ("source_event_id", pa.string()),
])
# Postponed and cancelled matches were not played, so they are not rest-day evidence.
NOT_PLAYED = {"STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_ABANDONED"}


def _scoreboard(client: httpx.Client, competition: str, year: int) -> dict[str, Any] | None:
    for attempt in range(3):
        try:
            response = client.get(
                f"{API}/{competition}/scoreboard", params={"dates": year, "limit": 1000}
            )
            if response.status_code in {400, 404}:
                return None  # The competition has no data for this year.
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError):
            time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"ESPN scoreboard request failed: {competition} {year}")


def match_rows(payload: dict[str, Any], competition: str) -> Iterable[dict[str, Any]]:
    """One row per mapped club per match in a scoreboard payload."""
    for event in payload.get("events", []):
        status = str(event["status"]["type"]["name"])
        if status in NOT_PLAYED:
            continue
        sides = event["competitions"][0]["competitors"]
        if len(sides) != 2:
            continue
        kickoff = datetime.fromisoformat(str(event["date"]))
        for side, other in (sides, sides[::-1]):
            team = CLUBS.get(side["team"]["displayName"])
            if team is None:
                continue
            yield {
                "team_name": team,
                "competition": competition,
                "kickoff_time": kickoff.astimezone(UTC),
                "opponent_name": str(other["team"]["displayName"]),
                "home": side.get("homeAway") == "home",
                "status": status,
                "source_event_id": str(event["id"]),
            }


def fetch_all_competitions(
    *,
    years: Iterable[int] | None = None,
    output: Path = OUTPUT,
    raw_root: Path = RAW_ROOT,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Fetch the given calendar years (default: the current and next) and rebuild the table.

    Earlier years are read from the saved raw payloads, so a weekly run makes
    about two dozen requests.
    """
    ensure_layout()
    now = datetime.now(UTC)
    wanted = set(years) if years is not None else {now.year, now.year + 1}
    raw_root.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=40, headers={"User-Agent": "Mozilla/5.0"}, trust_env=False) as client:
        for competition in COMPETITIONS:
            for year in sorted(wanted):
                if progress:
                    progress(f"All competitions: {competition} {year}")
                payload = _scoreboard(client, competition, year)
                path = raw_root / f"{competition}-{year}.json"
                if payload is None or not payload.get("events"):
                    continue
                if len(payload["events"]) >= 1000:
                    raise RuntimeError(f"ESPN result may be truncated: {competition} {year}")
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(payload), encoding="utf-8")
                tmp.replace(path)
                time.sleep(0.3)
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for path in sorted(raw_root.glob("*.json")):
        competition = path.stem.rsplit("-", 1)[0]
        for row in match_rows(json.loads(path.read_text(encoding="utf-8")), competition):
            seen[(row["team_name"], row["source_event_id"])] = row
    rows = sorted(seen.values(), key=lambda r: (r["team_name"], r["kickoff_time"]))
    write_table(pa.Table.from_pylist(rows, schema=SCHEMA), output)
    return {
        "rows": len(rows),
        "clubs": len({r["team_name"] for r in rows}),
        "first": rows[0]["kickoff_time"].isoformat() if rows else None,
        "last": max(r["kickoff_time"] for r in rows).isoformat() if rows else None,
        "output": str(output),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backfill", action="store_true",
                        help=f"fetch every year from {FIRST_YEAR}, not only this year and next")
    args = parser.parse_args()
    years = range(FIRST_YEAR, datetime.now(UTC).year + 2) if args.backfill else None
    print(json.dumps(fetch_all_competitions(years=years, progress=print), indent=2))


if __name__ == "__main__":
    main()
