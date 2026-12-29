"""Collect real mini-leagues to test the league simulator against.

Starts from the managers in our own leagues, takes the other private leagues
they play in, and saves each league's members and every member's weekly
scores this season. Only public FPL pages are read; downloads are cached in
data/analysis/leagues/cache, so an interrupted run carries on where it stopped.

Usage: .venv/bin/python scripts/collect_league_sample.py --leagues 300
Writes data/analysis/leagues/sample.json (not in git: it holds other managers' ids).
"""

import argparse
import json
import random

from fplagent_data.league_tracker import (
    DEFAULT_DIRECTORY,
    league_table,
    load_leagues,
    new_client,
    public_get,
)

CACHE = DEFAULT_DIRECTORY / "cache"
OUTPUT = DEFAULT_DIRECTORY / "sample.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--leagues", type=int, default=300)
    parser.add_argument("--min-size", type=int, default=5)
    parser.add_argument("--max-size", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261229)
    args = parser.parse_args()
    own = load_leagues()
    if own is None:
        raise SystemExit("Run fplagent_data.league_tracker first")
    rng = random.Random(args.seed)
    seeds = sorted(int(key) for key in own["managers"])
    skip = {int(league["league_id"]) for league in own["leagues"]}
    candidates: dict[int, int] = {}
    with new_client() as client:
        for index, entry_id in enumerate(seeds, start=1):
            entry = public_get(client, f"entry/{entry_id}/", cache=CACHE)
            for league in (entry or {}).get("leagues", {}).get("classic", []):
                size = int(league.get("rank_count") or 0)
                if (
                    league["league_type"] == "x"
                    and args.min_size <= size <= args.max_size
                    and int(league["id"]) not in skip
                ):
                    candidates[int(league["id"])] = size
            print(f"seed manager {index}/{len(seeds)}: {len(candidates)} leagues found", flush=True)
        chosen = sorted(candidates)
        rng.shuffle(chosen)
        chosen = chosen[: args.leagues]
        leagues = []
        histories: dict[int, dict[int, int]] = {}
        for index, league_id in enumerate(chosen, start=1):
            _, rows = league_table(client, league_id, cache=CACHE)
            members = [int(row["entry"]) for row in rows]
            for member in members:
                if member in histories:
                    continue
                history = public_get(client, f"entry/{member}/history/", cache=CACHE) or {}
                histories[member] = {
                    int(row["event"]): int(row["points"]) - int(row["event_transfers_cost"])
                    for row in history.get("current", [])
                }
            leagues.append({"league_id": league_id, "members": members})
            print(f"league {index}/{len(chosen)}: {len(histories)} managers", flush=True)
            OUTPUT.write_text(
                json.dumps(
                    {
                        "leagues": leagues,
                        "weekly_points": {str(k): v for k, v in histories.items()},
                    }
                ),
                encoding="utf-8",
            )
    print(f"saved {len(leagues)} leagues, {len(histories)} managers to {OUTPUT}")


if __name__ == "__main__":
    main()
