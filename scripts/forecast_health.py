"""Weekly health check of the live forecasts against what happened.

Reads every published weekly decision this season, fetches the finished
Gameweeks' points and scores from FPL's public API, and writes
reports/forecast-health.md. It answers, with this season's own numbers:

- Do likely starters score what the forecast says, by position?
- Are players in form over-rated, or out of form under-rated?
- Are the chances of a blank or a haul right, and is the fallback spread in use?
- Are the team goal forecasts behind each fixture right?
- Did the manager's transfers beat keeping the sold player?

A check is flagged WATCH when its 95% interval excludes "no problem". One
flagged week is not a reason to change the model: test any fix on past
seasons first (scripts/research_lineup_swing.py).

Usage: .venv/bin/python scripts/forecast_health.py --entry-id ENTRY_ID
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import numpy as np

API = "https://fantasy.premierleague.com/api"
DECISIONS = Path("data/decisions/weekly")
REPORT = Path("reports/forecast-health.md")
MIN_FORECAST = 3.0
MIN_PLAY = 0.8
TRANSFER_WEEKS = 4


def _get(client, path):
    response = client.get(f"{API}/{path}")
    response.raise_for_status()
    return response.json()


def _latest_decision(event: int) -> dict | None:
    files = sorted((DECISIONS / f"event-{event}").glob("*.json"), key=lambda p: p.stat().st_mtime)
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def _clustered_slope(x, y, groups):
    design = np.column_stack([np.ones(len(y)), x])
    beta = np.linalg.lstsq(design, y, rcond=None)[0]
    residual = y - design @ beta
    bread = np.linalg.inv(design.T @ design)
    meat = np.zeros((2, 2))
    for group in np.unique(groups):
        score = design[groups == group].T @ residual[groups == group]
        meat += np.outer(score, score)
    return float(beta[1]), float(1.96 * np.sqrt((bread @ meat @ bread)[1, 1]))


def _gap(values):
    """Mean and 95% half-width."""
    values = np.asarray(values, float)
    return float(values.mean()), float(1.96 * values.std() / np.sqrt(len(values)))


def _flag(ok: bool) -> str:
    return "OK" if ok else "WATCH"


def build(entry_id: int) -> str:
    with httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0"}) as client:
        bootstrap = _get(client, "bootstrap-static/")
        finished = [e["id"] for e in bootstrap["events"] if e["finished"]]
        names = {p["id"]: p["web_name"] for p in bootstrap["elements"]}
        live = {
            event: {e["id"]: e["stats"]["total_points"]
                    for e in _get(client, f"event/{event}/live/")["elements"]}
            for event in finished
        }
        goals = {}
        for fixture in _get(client, "fixtures/"):
            if fixture["finished"] and fixture["event"]:
                goals[(fixture["event"], fixture["team_h"])] = fixture["team_h_score"]
                goals[(fixture["event"], fixture["team_a"])] = fixture["team_a_score"]
        history = _get(client, f"entry/{entry_id}/history/")
        transfers = _get(client, f"entry/{entry_id}/transfers/")

    players, teams = [], []
    for event in finished:
        decision = _latest_decision(event)
        if decision is None:
            continue
        seen = {}
        for row in decision.get("event_player_forecasts", {}).values():
            if float(row.get("fixture_count", 1)) != 1:
                continue
            player = int(row["element"])
            inputs = row.get("forecast_diagnosis_inputs") or {}
            if "team_expected_goals" in inputs:
                seen[int(row["team_id"])] = float(inputs["team_expected_goals"])
            forecast = float(row["expected_points"])
            if forecast < MIN_FORECAST or float(row["p_play"]) < MIN_PLAY or player not in live[event]:
                continue
            last3 = [live[e].get(player, 0) for e in (event - 1, event - 2, event - 3) if e in live]
            pmf = row.get("points_pmf") or {}
            blank = sum(v for k, v in pmf.items() if int(k) <= 2) if pmf else np.nan
            haul = sum(v for k, v in pmf.items() if int(k) >= 10) if pmf else np.nan
            players.append((event, row["position"], forecast, live[event][player],
                            np.mean(last3) if len(last3) == 3 else np.nan, blank, haul,
                            row.get("distribution_fallback") or ""))
        teams += [(event, xg, goals[(event, team)]) for team, xg in seen.items()
                  if (event, team) in goals]
    if not players:
        raise SystemExit("No published decisions with finished Gameweeks were found.")

    events = np.array([p[0] for p in players])
    position = np.array([p[1] for p in players])
    forecast = np.array([p[2] for p in players])
    actual = np.array([p[3] for p in players], float)
    last3 = np.array([p[4] for p in players], float)
    lines = [
        "# Forecast health",
        "",
        (f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC from the published decisions for "
        f"GW{events.min()} to GW{events.max()} ({len(players)} likely-starter forecasts: "
        f"forecast of {MIN_FORECAST:.0f}+ points and {MIN_PLAY:.0%}+ to play)."),
        "",
        ("WATCH means the 95% interval excludes \"no problem\". Test any fix on past seasons "
        "before changing the model."),
        "",
        "## Do players score what the forecast says?",
        "",
        "| Group | Forecasts | Forecast | Actual | Gap (95%) | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for label, mask in [("All", np.ones(len(actual), bool))] + [
        (p, position == p) for p in ("GK", "DEF", "MID", "FWD")
    ]:
        mean, half = _gap(actual[mask] - forecast[mask])
        lines.append(f"| {label} | {mask.sum()} | {forecast[mask].mean():.2f} | "
                     f"{actual[mask].mean():.2f} | {mean:+.2f} ± {half:.2f} | "
                     f"{_flag(abs(mean) <= half)} |")
    slope, half = _clustered_slope(forecast, actual, events)
    lines += [
        "",
        (f"Spread: one extra forecast point has meant **{slope:.2f} ± {half:.2f}** actual points "
        f"({_flag(abs(slope - 1) <= half)}). Below 1 means gaps between players are overstated."),
        "",
        "## Is recent form over-rated?",
        "",
        "| Last three Gameweeks | Forecasts | Forecast | Actual | Gap (95%) | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    known = ~np.isnan(last3)
    cold, hot = np.quantile(last3[known], [0.25, 0.75])
    for label, mask in (("Cold (bottom quarter)", known & (last3 <= cold)),
                        ("Hot (top quarter)", known & (last3 >= hot))):
        mean, half = _gap(actual[mask] - forecast[mask])
        lines.append(f"| {label} | {mask.sum()} | {forecast[mask].mean():.2f} | "
                     f"{actual[mask].mean():.2f} | {mean:+.2f} ± {half:.2f} | "
                     f"{_flag(abs(mean) <= half)} |")

    blank = np.array([p[5] for p in players], float)
    haul = np.array([p[6] for p in players], float)
    fallback = np.array([bool(p[7]) for p in players])
    has_shape = ~np.isnan(blank)
    lines += [
        "",
        "## Are the chances of a blank or a haul right?",
        "",
        "The average can be right while the spread is wrong. This checks the spread.",
        "",
        ("| Group | Forecasts | Blank (2 or fewer): model | Actual | Haul (10+): model | Actual "
        "| Status |"),
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for label, mask in (("All", has_shape), ("Forecast 5+", has_shape & (forecast >= 5.0))):
        if mask.sum() < 20:
            continue
        real_blank, real_haul = np.mean(actual[mask] <= 2), np.mean(actual[mask] >= 10)
        half = 1.96 * np.sqrt(real_blank * (1 - real_blank) / mask.sum())
        lines.append(f"| {label} | {mask.sum()} | {blank[mask].mean():.0%} | {real_blank:.0%} | "
                     f"{haul[mask].mean():.0%} | {real_haul:.0%} | "
                     f"{_flag(abs(blank[mask].mean() - real_blank) <= max(half, 0.10))} |")
    latest = events == events.max()
    lines += [
        "",
        (f"Latest Gameweek on the cruder fallback spread: **{fallback[latest].mean():.0%}** of "
        f"forecasts ({_flag(fallback[latest].mean() < 0.5)}). The fallback understates both "
        "blanks and hauls for the best players."),
    ]

    team_xg = np.array([t[1] for t in teams])
    team_goals = np.array([t[2] for t in teams], float)
    lines += [
        "",
        "## Are the team goal forecasts right?",
        "",
        f"{len(teams)} team-matches.",
        "",
        "| Forecast goals | Matches | Forecast | Scored | Gap (95%) | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for low, high in ((0, 1.0), (1.0, 1.3), (1.3, 1.6), (1.6, 2.0), (2.0, 9)):
        mask = (team_xg >= low) & (team_xg < high)
        if mask.sum() < 5:
            continue
        mean, half = _gap(team_goals[mask] - team_xg[mask])
        label = f"{low:.1f} to {high:.1f}" if high < 9 else f"{low:.1f}+"
        lines.append(f"| {label} | {mask.sum()} | {team_xg[mask].mean():.2f} | "
                     f"{team_goals[mask].mean():.2f} | {mean:+.2f} ± {half:.2f} | "
                     f"{_flag(abs(mean) <= half)} |")

    free_hits = {c["event"] for c in history["chips"] if c["name"] == "freehit"}
    last = max(finished)
    rows, gains = [], []
    for transfer in sorted(transfers, key=lambda t: t["event"]):
        event = transfer["event"]
        weeks = [e for e in range(event, min(event + TRANSFER_WEEKS, last + 1)) if e in live]
        if event in free_hits or len(weeks) < 2:
            continue
        bought = sum(live[e].get(transfer["element_in"], 0) for e in weeks)
        sold = sum(live[e].get(transfer["element_out"], 0) for e in weeks)
        gains.append((bought - sold) / len(weeks))
        rows.append(f"| {event} | {names.get(transfer['element_in'], '?')} | {bought} | "
                    f"{names.get(transfer['element_out'], '?')} | {sold} | {len(weeks)} | "
                    f"{bought - sold:+d} |")
    lines += ["", "## Did the transfers pay?", ""]
    if gains:
        mean, half = _gap(gains)
        lines += [
            (f"{len(gains)} transfers (Free Hit weeks excluded), each scored over its first "
            f"{TRANSFER_WEEKS} Gameweeks: bought players beat sold players by "
            f"**{mean:+.2f} ± {half:.2f} points a week** ({_flag(mean + half >= 0)}); "
            f"{np.mean(np.array(gains) > 0):.0%} came out ahead."),
            "",
            "| GW | Bought | Points | Sold | Points | Weeks | Difference |",
            "| --- | --- | --- | --- | --- | --- | --- |",
            *rows,
        ]
    average = {e["id"]: e["average_entry_score"] for e in bootstrap["events"]}
    weeks = [w for w in history["current"] if w["event"] in finished]
    lines += [
        "",
        "## Season so far",
        "",
        "| GW | Points | Average | Bench points | Overall rank |",
        "| --- | --- | --- | --- | --- |",
        *[f"| {w['event']} | {w['points']} | {average[w['event']]} | {w['points_on_bench']} | "
          f"{w['overall_rank']:,} |" for w in weeks],
        "",
        (f"Total against the average manager: "
        f"**{sum(w['points'] - average[w['event']] for w in weeks):+d} points** over "
        f"{len(weeks)} Gameweeks."),
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry-id", type=int, required=True)
    parser.add_argument("--output", type=Path, default=REPORT)
    args = parser.parse_args()
    args.output.write_text(build(args.entry_id), encoding="utf-8")
    print(f"wrote {args.output}")
