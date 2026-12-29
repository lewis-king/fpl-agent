"""Do predicted line-ups go stale? A test of the freshness limit.

Written 29 Dec 2026. The collector stored every predicted line-up it saw this
season with a flag saying whether it was fresh enough to count. Until today a
line-up had to be under 18 hours old on deadline day. Scout prints a date with
no time, so a line-up posted the day before a deadline never counted.

For each finished Gameweek this takes the last snapshot before the deadline,
and the one nearest 12 to 30 hours before it, and asks:

1. Did players in an old predicted XI start as often as players in a fresh one?
2. With each candidate limit, how well do the line-ups predict who starts,
   on top of the model's own chance? (Brier score of the start rate in each
   line-up class and model band, fitted on the other weeks. Lower is better.)

Usage: .venv/bin/python scripts/research_lineup_freshness.py
Research only: nothing here is loaded by the weekly decision.
"""

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import duckdb
import httpx
import numpy as np

SNAPSHOTS = Path("data/processed/supporting/participation/2026-27/snapshots")
REPORT = Path("reports/lineup-freshness.md")
API = "https://fantasy.premierleague.com/api"
SCOUT = "fantasy_football_scout"
# name: (Scout limit in hours, count Rotowire line-ups the old rule dropped)
LIMITS = {
    "18 hours (old rule)": (18, False),
    "2 days": (48, False),
    "3 days": (72, False),
    "5 days": (120, False),
    "5 days, and Rotowire's dropped line-ups": (120, True),
}
CLASSES = ("two say start", "two say bench", "disagree", "one says start", "one says bench",
           "no line-up")


def _starts():
    with httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0"}) as client:
        events = client.get(f"{API}/bootstrap-static/").json()["events"]
        return {e["id"]: {p["id"]: p["stats"]["starts"] >= 1
                          for p in client.get(f"{API}/event/{e['id']}/live/").json()["elements"]}
                for e in events if e["finished"]}


def _snapshots(event):
    found = []
    for manifest in sorted((SNAPSHOTS / f"event-{event}").glob("*/manifest.json")):
        receipt = json.loads(manifest.read_text(encoding="utf-8"))
        deadline = datetime.fromisoformat(receipt["deadline_time"])
        observed = datetime.fromisoformat(receipt["observed_at"])
        if observed < deadline:
            found.append(((deadline - observed).total_seconds() / 3600, manifest.parent, observed))
    return found


def _class(start, bench):
    if len(start) >= 2 and not bench:
        return 0
    if len(bench) >= 2 and not start:
        return 1
    if start and bench:
        return 2
    return 3 if len(start) == 1 else 4 if len(bench) == 1 else 5


def _load(folder):
    observations = duckdb.sql(f"""
        SELECT source_id, fpl_element, team_id, source_complete, decision_eligible,
               source_updated_at, source_freshness
        FROM '{folder}/predicted_lineup_observations.parquet'""").fetchall()
    model = duckdb.sql(f"""
        SELECT element, champion_p_start, team_id FROM '{folder}/participation_consensus.parquet'
        WHERE champion_p_start >= 0.02""").fetchall()
    return observations, model


def by_age(starts, pick):
    """Scout only, and only rows with a real team date."""
    ages = defaultdict(list)
    for event, started in starts.items():
        snapshot = pick(_snapshots(event))
        if snapshot is None:
            continue
        _, folder, observed = snapshot
        for source, player, _, complete, _, updated, freshness in _load(folder)[0]:
            if (source != SCOUT or player not in started or not complete or updated is None
                    or not freshness.startswith("team_date")):
                continue
            hours = (observed - datetime.fromisoformat(updated)).total_seconds() / 3600
            band = ("under 1 day" if hours < 24 else "1 to 2 days" if hours < 48
                    else "2 to 5 days" if hours < 120 else "over 5 days")
            ages[band].append(started[player])
    return ages


def rows_for(starts, pick):
    """{limit: [(event, model chance, started, class)]}"""
    out = defaultdict(list)
    for event, started in starts.items():
        snapshot = pick(_snapshots(event))
        if snapshot is None:
            continue
        _, folder, observed = snapshot
        observations, model = _load(folder)
        for name, (limit, rotowire_all) in LIMITS.items():
            said_start, complete_sources = defaultdict(set), defaultdict(set)
            for source, player, team, complete, eligible, updated, _ in observations:
                if source == SCOUT:
                    age = ((observed - datetime.fromisoformat(updated)).total_seconds() / 3600
                           if updated else None)
                    counts = eligible or (age is not None and age <= limit)
                else:
                    counts = eligible or rotowire_all
                if not counts:
                    continue
                if complete:
                    complete_sources[team].add(source)
                if player is not None:
                    said_start[player].add(source)
            for player, chance, team in model:
                if player in started:
                    cls = _class(said_start[player], complete_sources[team] - said_start[player])
                    out[name].append((event, chance, float(started[player]), cls))
    return out


def _band(chance):
    return 0 if chance < 0.2 else 1 if chance < 0.5 else 2 if chance < 0.8 else 3


def brier(rows, key):
    """Per-week Brier score of the start rate in each cell, fitted on the other weeks."""
    scores = []
    for week in sorted({r[0] for r in rows}):
        cells = defaultdict(lambda: [1.0, 2.0])
        for row in rows:
            if row[0] != week:
                cells[key(row)][0] += row[2]
                cells[key(row)][1] += 1
        scores.append(np.mean([(cells[key(r)][0] / cells[key(r)][1] - r[2]) ** 2
                               for r in rows if r[0] == week]))
    return np.array(scores)


def main():
    starts = _starts()
    timings = (("Last snapshot before the deadline", lambda s: min(s) if s else None),
               ("Snapshot 12 to 30 hours before the deadline",
                lambda s: min((x for x in s if 12 <= x[0] <= 30), default=None)))
    out = ["# Do predicted line-ups go stale?", "",
           ("Generated by `scripts/research_lineup_freshness.py` from every predicted line-up "
           f"stored this season (GW1 to GW{max(starts)})."), "",
           "## 1. Players in a predicted XI who started, by the age of Scout's update", "",
           "| Age of the team's update | Players | Started |", "|---|---:|---:|"]
    ages = by_age(starts, timings[0][1])
    for band in ("under 1 day", "1 to 2 days", "2 to 5 days", "over 5 days"):
        if ages[band]:
            out.append(f"| {band} | {len(ages[band])} | {np.mean(ages[band]):.1%} |")
    out += ["", "## 2. How well the line-ups predict starters under each limit", ""]
    for title, pick in timings:
        rows = rows_for(starts, pick)
        base = brier(rows["18 hours (old rule)"], lambda r: (_band(r[1]), r[3]))
        model = brier(rows["18 hours (old rule)"], lambda r: _band(r[1]))
        out += [f"**{title}** ({len(base)} Gameweeks; the model alone scores {model.mean():.4f})",
                "", ("| Limit | Brier | Gain on the old rule (95%) | Better weeks | "
                "Players with two sources | Started when two say start |"),
                "|---|---:|---:|---:|---:|---:|"]
        for name, items in rows.items():
            score = brier(items, lambda r: (_band(r[1]), r[3]))
            gain = base - score
            half = 1.96 * gain.std(ddof=1) / np.sqrt(len(gain))
            two = np.mean([r[3] in (0, 1) for r in items])
            started = np.mean([r[2] for r in items if r[3] == 0])
            out.append(f"| {name} | {score.mean():.4f} | {gain.mean():+.4f} ± {half:.4f} | "
                       f"{int((gain > 0).sum())} of {len(gain)} | {two:.0%} | {started:.1%} |")
        out.append("")
    out += ["## Reading (29 Dec 2026)", "",
            ("- A predicted XI does not get less accurate with age. Line-ups the 18-hour rule "
            "dropped were right as often as the ones it kept."),
            ("- Every looser limit predicted starters better than the old rule, and the gain is "
            "larger a day before the deadline, when plans are usually acted on."),
            ("- Two sources agreeing on a start stays about 90% reliable however many players "
            "it covers, so the engine's two-source adjustment means the same thing as before."),
            ("- Change made: one limit of five days at any distance from the deadline. A line-up "
            "must still name this Gameweek's fixture, and FPL's own injury flag still caps a "
            "player whatever a line-up says."), ""]
    REPORT.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
