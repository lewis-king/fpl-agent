"""Where do we gain and lose points against high-ranked managers?

Downloads the public picks of managers ranked around 1,000 and 5,000 for every
finished Gameweek, then splits our gap to them into captaincy, points left on
the bench, hits, chips and player choice. Only public FPL pages are read.

The comparison flatters them: these managers are ranked high because their
season has gone well, so some of the gap is their luck.

Usage: .venv/bin/python scripts/field_gap.py --entry-id <your FPL entry id>
Writes reports/field-gap.md. Downloads are kept in data/analysis/elite/cache.
"""

import argparse
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import httpx
import numpy as np

API = "https://fantasy.premierleague.com/api/"
CACHE = Path("data/analysis/elite/cache")
REPORT = Path("reports/field-gap.md")
PAGES = (20, 21, 100, 101)  # overall standings pages: ranks ~1,000 and ~5,000
PER_PAGE = 25


def _get(client: httpx.Client, route: str, *, fresh: bool = False):
    path = CACHE / (route.strip("/").replace("/", "_").replace("?", "_") + ".json")
    if path.exists() and not fresh:
        return json.loads(path.read_text())
    for attempt in range(4):
        try:
            response = client.get(API + route)
            response.raise_for_status()
            data = response.json()
            path.write_text(json.dumps(data))
            time.sleep(0.05)
            return data
        except (httpx.HTTPError, ValueError):
            time.sleep(2 * (attempt + 1))
    raise SystemExit(f"Public FPL request failed: {route}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--entry-id", type=int, required=True)
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    client = httpx.Client(timeout=30, headers={"User-Agent": "fpl-research"})
    boot = _get(client, "bootstrap-static/", fresh=True)
    names = {e["id"]: e["web_name"] for e in boot["elements"]}
    done = [e["id"] for e in boot["events"] if e["finished"]]
    if not done:
        raise SystemExit("No Gameweek has finished yet.")
    field = []
    for page in PAGES:
        standings = _get(client, f"leagues-classic/314/standings/?page_standings={page}", fresh=True)
        field += [row["entry"] for row in standings["standings"]["results"]][:PER_PAGE]
    live = {
        ev: {x["id"]: x["stats"]["total_points"] for x in _get(client, f"event/{ev}/live/")["elements"]}
        for ev in done
    }

    def week(entry: int, ev: int) -> dict:
        data = _get(client, f"entry/{entry}/event/{ev}/picks/")
        history, picks = data["entry_history"], data["picks"]
        armband = next((p for p in picks if p["multiplier"] > 1), None)
        named = next((p for p in picks if p["is_captain"]), None)
        return {
            "points": history["points"] - history["event_transfers_cost"],
            "hits": history["event_transfers_cost"],
            "bench": history["points_on_bench"],
            "captain": (armband["multiplier"] - 1) * live[ev].get(armband["element"], 0)
            if armband else 0,
            "captain_id": named["element"] if named else None,
            "chip": data["active_chip"],
            "xi": {p["element"] for p in picks if p["multiplier"] > 0},
        }

    weeks = {e: {ev: week(e, ev) for ev in done} for e in [*field, args.entry_id]}
    ours = weeks[args.entry_id]

    def field_mean(ev: int, key: str) -> float:
        return float(np.mean([weeks[e][ev][key] for e in field]))

    lines = [
        "# Gap to high-ranked managers",
        "",
        (f"Generated {time.strftime('%Y-%m-%d')} for GW{done[0]} to GW{done[-1]}, against "
        f"{len(field)} managers ranked around 1,000 and 5,000. They are ranked high partly "
        "because their season has gone well, so some of the gap is their luck."),
        "",
        "## Season totals",
        "",
        "| | Us | Them | Gap |",
        "|---|---:|---:|---:|",
    ]
    for label, key in (("Points", "points"), ("Captain's extra points", "captain"),
                       ("Points left on the bench", "bench"), ("Points spent on hits", "hits")):
        mine = sum(ours[ev][key] for ev in done)
        theirs = sum(field_mean(ev, key) for ev in done)
        lines.append(f"| {label} | {mine:.0f} | {theirs:.0f} | {mine - theirs:+.0f} |")
    lines += ["", "## Week by week", "",
              "| GW | Us | Them | Gap | Our captain | Their captain | Our bench | Their bench |",
              "|---:|---:|---:|---:|---|---|---:|---:|"]
    for ev in done:
        mine = ours[ev]
        popular, count = Counter(weeks[e][ev]["captain_id"] for e in field).most_common(1)[0]
        lines.append(
            f"| {ev} | {mine['points']} | {field_mean(ev, 'points'):.0f} | "
            f"{mine['points'] - field_mean(ev, 'points'):+.0f} | "
            f"{names.get(mine['captain_id'], '?')} (+{mine['captain']}) | "
            f"{names.get(popular, '?')} {count / len(field):.0%} (+{field_mean(ev, 'captain'):.0f}) | "
            f"{mine['bench']} | {field_mean(ev, 'bench'):.0f} |"
        )
    half = done[len(done) // 2:]
    lines += ["", (f"Last {len(half)} Gameweeks: us "
              f"{sum(ours[ev]['points'] for ev in half)}, them "
              f"{sum(field_mean(ev, 'points') for ev in half):.0f}."), ""]
    gain, held = defaultdict(float), defaultdict(float)
    for ev in done:
        counts = Counter(p for e in field for p in weeks[e][ev]["xi"])
        for player in set(counts) | ours[ev]["xi"]:
            edge = counts.get(player, 0) / len(field) - (player in ours[ev]["xi"])
            gain[player] += edge * live[ev].get(player, 0)
            held[player] += edge
    ranked = sorted(gain.items(), key=lambda item: -item[1])
    lines += ["## Players", "",
              ("Points they gained on us by starting a player more often than we did, and the "
              "reverse."), "", "| They gained | Points | We gained | Points |", "|---|---:|---|---:|"]
    for (theirs, lost), (mine, won) in zip(ranked[:10], reversed(ranked[-10:])):
        lines.append(
            f"| {names[theirs]} ({held[theirs]:+.0f} starts) | {lost:+.0f} | "
            f"{names[mine]} ({-held[mine]:+.0f} starts) | {-won:+.0f} |"
        )
    lines += ["", "## Their chips", ""]
    for chip, label in (("wildcard", "Wildcard"), ("freehit", "Free Hit"),
                        ("3xc", "Triple Captain"), ("bboost", "Bench Boost")):
        used = Counter(ev for e in field for ev in done if weeks[e][ev]["chip"] == chip)
        when = ", ".join(f"GW{ev} ({n})" for ev, n in sorted(used.items())) or "none"
        lines.append(f"- **{label}:** {when}. Not yet played: "
                     f"{1 - sum(used.values()) / len(field):.0%}.")
    REPORT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
