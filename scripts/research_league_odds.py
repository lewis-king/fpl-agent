"""Are the league simulator's chances right, and what is risk worth?

Part 1 stands at an earlier Gameweek in several hundred real mini-leagues,
fits the model on the weeks up to then only, quotes every manager's chance of
a top-three finish at the latest finished Gameweek, and compares the quotes
with what happened.

Part 2 takes our own leagues and asks what a riskier strategy is worth: for
each mix of "expected points given up a week" and "extra swing a week", the
expected number of leagues finished in the top three.

Usage: .venv/bin/python scripts/research_league_odds.py --entry-id <id>
Needs scripts/collect_league_sample.py and fplagent_data.league_tracker first.
Writes reports/league-odds.md (totals only, no manager or league names).
"""

import argparse
import itertools
import json
from pathlib import Path

import numpy as np

from fplagent_data.league_tracker import DEFAULT_DIRECTORY, load_leagues
from fplagent_engine.league_sim import TOP, fit_manager_model, league_chances, simulate_league

REPORT = Path("reports/league-odds.md")
BINS = (0.0, 0.02, 0.05, 0.10, 0.20, 0.40, 0.60, 0.80, 0.95, 1.0001)
SEASON_WEEKS = 38


def _history(sample: dict) -> dict[int, dict[int, int]]:
    return {
        int(entry): {int(event): points for event, points in weeks.items()}
        for entry, weeks in sample["weekly_points"].items()
    }


def backtest(sample: dict, *, start: int, end: int, simulations: int) -> dict:
    history = _history(sample)
    model = fit_manager_model(history, events=range(1, start + 1))
    quoted, happened, naive, behind = [], [], [], []
    for league in sample["leagues"]:
        members = [m for m in league["members"] if len(history.get(m, {})) >= end]
        if len(members) < 5:
            continue
        then = [sum(p for e, p in history[m].items() if e <= start) for m in members]
        final = [sum(p for e, p in history[m].items() if e <= end) for m in members]
        levels, sds = zip(
            *(model.level({e: p for e, p in history[m].items() if e <= start}) for m in members),
            strict=True,
        )
        places = simulate_league(
            then, levels, sds, weeks_left=end - start, model=model, simulations=simulations,
            seed=league["league_id"],
        )
        cut_then = sorted(then, reverse=True)[TOP - 1]
        cut_final = sorted(final, reverse=True)[TOP - 1]
        for index in range(len(members)):
            quoted.append(float((places[:, index] <= TOP).mean()))
            happened.append(final[index] >= cut_final)
            naive.append(then[index] >= cut_then)
            behind.append((cut_then - then[index]) / (end - start))
    quoted_a, happened_a = np.array(quoted), np.array(happened, dtype=float)
    naive_a, behind_a = np.array(naive, dtype=float), np.array(behind)
    rows = []
    for low, high in itertools.pairwise(BINS):
        mask = (quoted_a >= low) & (quoted_a < high)
        if mask.sum():
            rows.append((low, min(high, 1.0), int(mask.sum()), quoted_a[mask].mean(),
                         happened_a[mask].mean()))
    chasers = []
    for low, high in ((2, 4), (4, 6), (6, 99)):
        mask = (behind_a >= low) & (behind_a < high)
        if mask.sum():
            chasers.append((low, high, int(mask.sum()), quoted_a[mask].mean(),
                            happened_a[mask].mean()))
    return {
        "start": start, "end": end, "managers": len(quoted), "rows": rows, "chasers": chasers,
        "brier": float(((quoted_a - happened_a) ** 2).mean()),
        "brier_naive": float(((naive_a - happened_a) ** 2).mean()),
        "skill_sd": model.skill_variance ** 0.5, "luck_sd": model.luck_variance ** 0.5,
    }


def risk_grid(own: dict, model, *, entry_id: int, weeks_left: int, simulations: int) -> dict:
    means = (0.0, -0.5, -1.0, -2.0)
    swings = (0.0, 4.0, 8.0, 12.0)
    grid = {}
    for mean in means:
        for swing in swings:
            results = [
                league_chances(
                    league, own["managers"], entry_id=entry_id, model=model,
                    weeks_left=weeks_left, simulations=simulations, seed=7,
                    my_extra_mean=mean, my_extra_sd=swing,
                )
                for league in own["leagues"]
            ]
            grid[(mean, swing)] = results
    return {"means": means, "swings": swings, "grid": grid}


def chip_weeks(end: int) -> list[str]:
    """What a chip week was worth: the score that week against the manager's own usual week."""
    histories = []
    for path in (DEFAULT_DIRECTORY / "cache").glob("entry_*_history.json"):
        data = json.loads(path.read_text())
        if data and len(data.get("current", [])) >= end:
            histories.append(data)
    by_week: dict[int, list[int]] = {}
    for data in histories:
        for row in data["current"]:
            by_week.setdefault(row["event"], []).append(row["points"] - row["event_transfers_cost"])
    means = {event: float(np.mean(values)) for event, values in by_week.items()}
    gains: dict[str, list[float]] = {}
    for data in histories:
        lead = {
            row["event"]: row["points"] - row["event_transfers_cost"] - means[row["event"]]
            for row in data["current"]
        }
        usual = float(np.mean(list(lead.values())))
        for chip in data["chips"]:
            if chip["event"] in lead:
                gains.setdefault(chip["name"], []).append(lead[chip["event"]] - usual)
    names = {"3xc": "Triple Captain", "bboost": "Bench Boost", "freehit": "Free Hit",
             "wildcard": "Wildcard"}
    lines = [
        "",
        "## 4. What a chip week was worth this season",
        "",
        (f"{len(histories)} managers. Points in the chip week above the manager's own usual "
        "week. Every rival gets the same chips again from GW20."),
        "",
        "| Chip | Times played | Average | Best one in ten | Best one in fifty |",
        "|---|---|---|---|---|",
    ]
    for key, label in names.items():
        values = np.array(gains.get(key, [0.0]))
        lines.append(
            f"| {label} | {len(values)} | {values.mean():+.1f} | "
            f"{np.percentile(values, 90):+.0f} | {np.percentile(values, 98):+.0f} |"
        )
    return lines


def recent_form(history: dict[int, dict[int, int]], end: int) -> list[str]:
    """Does a manager's recent run say more about what comes next than their early weeks?"""
    cut_a, cut_b = end // 3, 2 * end // 3
    rows = [weeks for weeks in history.values() if len(weeks) >= end]
    means = {e: float(np.mean([w[e] for w in rows])) for e in range(1, end + 1)}
    leads = np.array([[w[e] - means[e] for e in range(1, end + 1)] for w in rows])
    early, recent, later = (leads[:, :cut_a].mean(1), leads[:, cut_a:cut_b].mean(1),
                            leads[:, cut_b:].mean(1))
    design = np.c_[early, recent, np.ones(len(rows))]
    weights = np.linalg.lstsq(design, later, rcond=None)[0]
    return [
        "",
        "## 5. Does recent form count for more?",
        "",
        (f"{len(rows)} managers. Predicting GW{cut_b + 1} to GW{end} from GW1 to GW{cut_a} "
        f"(early) and GW{cut_a + 1} to GW{cut_b} (recent): a point a week of early lead carried "
        f"{weights[0]:.2f} forward, a point of recent lead {weights[1]:.2f}. Recent weeks count "
        "for a little more, and neither carries forward in full."),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--entry-id", type=int, required=True)
    parser.add_argument("--simulations", type=int, default=4000)
    args = parser.parse_args()
    sample = json.loads((DEFAULT_DIRECTORY / "sample.json").read_text())
    own = load_leagues()
    end = own["event"]
    lines = [
        "# League odds: are they right, and what is risk worth?",
        "",
        (f"Sample: {len(sample['leagues'])} real private mini-leagues of 5 to 40 managers "
        f"({len(sample['weekly_points'])} managers), this season to GW{end}. "
        "Made by `scripts/research_league_odds.py`."),
        "",
        "## 1. Quoted chance of a top-three finish against what happened",
        "",
    ]
    for start in (5, 8, 11):
        result = backtest(sample, start=start, end=end, simulations=args.simulations)
        print(result["start"], result["brier"], result["brier_naive"])
        lines += [
            (f"### Standing at GW{start}, {end - start} Gameweeks to go "
            f"({result['managers']} managers)"),
            "",
            "| Quoted chance | Managers | Average quote | Finished top three |",
            "|---|---|---|---|",
        ]
        lines += [
            f"| {low:.0%} to {high:.0%} | {n} | {quote:.1%} | {real:.1%} |"
            for low, high, n, quote, real in result["rows"]
        ]
        lines += [
            "",
            (f"Error score (lower is better): simulator {result['brier']:.4f}, "
            f"\"the current top three stay there\" {result['brier_naive']:.4f}. "
            f"Fitted from GW1 to GW{start}: managers' true levels differ by "
            f"{result['skill_sd']:.1f} points a week, weekly luck is {result['luck_sd']:.1f}."),
            "",
            "Managers who were chasing, by points a week they needed to gain on third place:",
            "",
            "| Needed a week | Managers | Average quote | Finished top three |",
            "|---|---|---|---|",
        ]
        lines += [
            f"| {low} to {high if high < 99 else 'more'} | {n} | {quote:.1%} | {real:.1%} |"
            for low, high, n, quote, real in result["chasers"]
        ]
        lines.append("")
    history = _history(sample)
    history.update({
        int(key): {int(e): p for e, p in value["weekly_points"].items()}
        for key, value in own["managers"].items()
    })
    model = fit_manager_model(history, events=range(1, end + 1))
    model.save()
    weeks_left = SEASON_WEEKS - end
    risk = risk_grid(own, model, entry_id=args.entry_id, weeks_left=weeks_left,
                     simulations=args.simulations * 5)
    base = risk["grid"][(0.0, 0.0)]
    lines += [
        f"## 2. Our leagues after GW{end}, {weeks_left} Gameweeks to go",
        "",
        "| League size | Rank | Behind first | Behind third | Win | Top three |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {r['size']} | {r['rank']} | {r['gap_to_first']} | {max(r['gap_to_top'], 0)} | "
        f"{r['win']:.1%} | {r['top']:.1%} |"
        for r in base
    ]
    lines += [
        "",
        "## 3. What a riskier strategy is worth",
        "",
        ("Expected number of our leagues finished in the top three. Rows give up expected "
        "points every week; columns add swing of our own (standard deviation, points a week)."),
        "",
        "| Given up a week | " + " | ".join(f"swing +{s:.0f}" for s in risk["swings"]) + " |",
        "|---|" + "---|" * len(risk["swings"]),
    ]
    for mean in risk["means"]:
        cells = [
            f"{sum(r['top'] for r in risk['grid'][(mean, swing)]):.2f}"
            for swing in risk["swings"]
        ]
        lines.append(f"| {-mean:.1f} | " + " | ".join(cells) + " |")
    lines += ["", "Expected number of leagues won, same layout:", "",
              "| Given up a week | " + " | ".join(f"swing +{s:.0f}" for s in risk["swings"]) + " |",
              "|---|" + "---|" * len(risk["swings"])]
    for mean in risk["means"]:
        cells = [
            f"{sum(r['win'] for r in risk['grid'][(mean, swing)]):.2f}"
            for swing in risk["swings"]
        ]
        lines.append(f"| {-mean:.1f} | " + " | ".join(cells) + " |")
    lines += chip_weeks(end)
    lines += recent_form(history, end)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()
