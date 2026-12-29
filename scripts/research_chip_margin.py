"""Is the chip waiting margin right? A stopping test on measured look-ahead error.

Written 29 Dec 2026. `chip_timing.team_chip_wait_margin` plays a one-week chip
now only when now beats its best later week by a margin: 1.0 point with six or
more spare weeks, shrinking to zero at expiry. Both numbers were judgements.

Past seasons hold one forecast per player per week, so they cannot say how
good a look-ahead chip value is. This season can: every published decision
since GW11 stored the planner's value for each later week. So:

1. Measure, by weeks ahead, how the look-ahead value compared with the value
   the same week had when it arrived (bias, error, how much it foresaw).
2. Replay the stopping problem over a 19-week half for many margins and
   spare-week constants, in worlds built from those measurements, and for
   Triple Captain also on the real weekly best-captain forecasts of three
   past seasons. Score is the week-of value of the week the chip was played.

Usage: PYTHONPATH=src:scripts .venv/bin/python scripts/research_chip_margin.py
Research only: nothing here is loaded by the weekly decision.
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from research_premium_bias import _best_squad, _past_rows

from fplagent_engine.chip_timing import calendar_verdict

DECISIONS = Path("data/decisions/weekly")
REPORT = Path("reports/chip-margin.md")
CHIPS = ("bench_boost", "triple_captain")
WEEKS = 19
SIMULATIONS = 20_000
MARGINS = (-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0)  # below zero plays before now is best
SPARE = (1, 3, 6, 10)  # spare weeks at which the margin is full; 1 is close to flat
SEED = 11


def lookahead_history():
    """{chip: {(decision week, target week): value}}, last decision of each week."""
    history = defaultdict(dict)
    for folder in sorted(DECISIONS.glob("event-*"), key=lambda p: int(p.name.split("-")[1])):
        week = int(folder.name.split("-")[1])
        for path in sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime):
            decision = json.loads(path.read_text(encoding="utf-8"))
            calendar = (((decision.get("chip_strategy") or {}).get("squad_timing") or {})
                        .get("chip_calendar") or {})
            for row in calendar.get("gains_by_event") or []:
                for chip in CHIPS:
                    if row.get(chip) is not None:
                        history[chip][(week, int(row["event"]))] = float(row[chip])
    return history


def measure(values):
    final = {w: v for (d, w), v in values.items() if d == w}
    pairs = [(v, final[w], w - d) for (d, w), v in values.items() if w > d and w in final]
    ahead, arrived = (np.array([p[i] for p in pairs]) for i in (0, 1))
    week_of = np.array(list(final.values()))
    error = arrived - ahead
    by_target = defaultdict(list)
    for (_, w), e in zip([(0, w) for (d, w) in values if w > d and w in final], error,
                         strict=True):
        by_target[w].append(e)
    target_means = np.array([np.mean(v) for v in by_target.values()])
    return {
        "weeks": len(final), "pairs": len(pairs),
        "week_of_mean": float(week_of.mean()), "week_of_sd": float(week_of.std(ddof=1)),
        "bias": float(-target_means.mean()),  # look-ahead minus arrival
        "bias_half": float(1.96 * target_means.std(ddof=1) / np.sqrt(len(target_means))),
        "error_sd": float(error.std(ddof=1)), "ahead_sd": float(ahead.std(ddof=1)),
        "foreseen": float(np.corrcoef(ahead, arrived)[0, 1]),
    }


def play_week(values, estimates, margin, spare_constant, other_chips=0):
    """Index of the week each simulation plays its chip. values[s, t]; estimates[s, t, w]."""
    sims, weeks = values.shape
    played = np.full(sims, -1)
    for t in range(weeks):
        open_ = played < 0
        if t == weeks - 1:
            played[open_] = t
            break
        spare = (weeks - t) - 1 - other_chips
        needed = margin * min(1.0, max(0, spare) / spare_constant)
        edge = values[:, t] - estimates[:, t, t + 1:].max(axis=1)
        played[open_ & (edge > needed)] = t
    return played


def world(rng, week_values, *, bias, foreseen, ahead_sd):
    """Look-ahead values for given week-of values.

    They spread ``ahead_sd`` across weeks, correlate ``foreseen`` with what
    arrives and read ``bias`` high. Most of the noise stays until the week
    arrives; a little changes from one decision to the next.
    """
    sims, weeks = week_values.shape
    mean = week_values.mean(axis=1, keepdims=True)
    slope = foreseen * ahead_sd / week_values.std(axis=1).mean()
    noise = ahead_sd * np.sqrt(1 - foreseen**2)
    lasting = rng.normal(0, noise * 0.95, (sims, 1, weeks))
    passing = rng.normal(0, noise * 0.3, (sims, weeks, weeks))
    return (mean + bias + slope * (week_values - mean))[:, None, :] + lasting + passing


def grid(values, estimates, other_chips):
    rows = np.arange(len(values))
    table = {}
    for margin in MARGINS:
        for spare in SPARE:
            weeks = play_week(values, estimates, margin, spare, other_chips)
            table[(margin, spare)] = float(values[rows, weeks].mean())
    return table


def check_against_engine(rng):
    """The fast replay must make the same call as the engine's own rule."""
    values = rng.normal(11, 2, (200, 8))
    estimates = world(rng, values, bias=1.2, foreseen=0.1, ahead_sd=0.8)
    mine = play_week(values, estimates, 1.0, 6)
    for s in range(len(values)):
        for t in range(values.shape[1]):
            gains = {"bench_boost": {t + 1: values[s, t],
                                     **{w + 1: estimates[s, t, w]
                                        for w in range(t + 1, values.shape[1])}}}
            if calendar_verdict(gains, event=t + 1)["play_now_chip"]:
                break
        assert t == mine[s], (s, t, mine[s])


def captain_sequences():
    """Best-captain forecast each week of each past half-season (real Triple Captain values)."""
    weeks = defaultdict(list)
    for row in _past_rows():
        if row["forecast"] >= 1.5:
            weeks[row["week"]].append(row)
    best = {}
    for week, players in weeks.items():
        _, captain = _best_squad(players, lambda p: p["forecast"])
        best[week] = players[captain]["forecast"]
    halves = []
    for season in sorted({w[0] for w in best}):
        for first in (1, 20):
            half = [best.get((season, e)) for e in range(first, first + WEEKS)]
            if all(v is not None for v in half):
                halves.append(half)
    return np.array(halves)


def _table(table, title):
    lines = [f"**{title}**", "", "| Margin | " + " | ".join(
        f"full at {s}+ spare" for s in SPARE) + " |",
        "|---|" + "---:|" * len(SPARE)]
    best = max(table.values())
    for margin in MARGINS:
        cells = []
        for spare in SPARE:
            value = table[(margin, spare)]
            cells.append(f"**{value:.2f}**" if best - value < 0.03 else f"{value:.2f}")
        lines.append(f"| {margin:+.1f} | " + " | ".join(cells) + " |")
    return [*lines, ""]


def main():
    rng = np.random.default_rng(SEED)
    check_against_engine(rng)
    history = lookahead_history()
    stats = {chip: measure(history[chip]) for chip in CHIPS if history[chip]}
    out = ["# Is the chip waiting margin right?", "",
           ("Generated by `scripts/research_chip_margin.py`. The rule in use is a margin of "
           "1.0 point, full with six or more spare weeks."), "",
           "## 1. How good were the planner's look-ahead values this season?", "",
           ("| Chip | Weeks | Week-of value | Look-ahead read high by (95%) | Look-ahead spread | "
           "Foreseen (correlation) |"), "|---|---:|---:|---:|---:|---:|"]
    for chip, s in stats.items():
        out.append(f"| {chip.replace('_', ' ').title()} | {s['weeks']} | "
                   f"{s['week_of_mean']:.1f} ± {s['week_of_sd']:.1f} sd | "
                   f"{s['bias']:+.2f} ± {s['bias_half']:.2f} | {s['ahead_sd']:.2f} sd | "
                   f"{s['foreseen']:.2f} |")
    out += ["", "## 2. Which margin scores most?", "",
            ("Average week-of value of the week the chip was played, over a 19-week half "
            f"({SIMULATIONS:,} simulations each). Bold is within 0.03 of the best. "
            "Three chips held, as in the second half."), ""]

    for chip, s in stats.items():
        values = rng.normal(s["week_of_mean"], s["week_of_sd"], (SIMULATIONS, WEEKS))
        label = chip.replace("_", " ").title()
        for name, bias in (("as measured", s["bias"]), ("if look-ahead were unbiased", 0.0)):
            estimates = world(rng, values, bias=bias, foreseen=max(0.0, s["foreseen"]),
                              ahead_sd=s["ahead_sd"])
            table = grid(values, estimates, other_chips=2)
            out += _table(table, f"{label}, {name} (best possible "
                                 f"{values.max(axis=1).mean():.2f}, first week "
                                 f"{values[:, 0].mean():.2f})")

    halves = captain_sequences()
    if len(halves):
        picks = rng.integers(0, len(halves), SIMULATIONS)
        values = halves[picks]
        tc = stats["triple_captain"]
        ahead_sd = halves.std() * tc["ahead_sd"] / tc["week_of_sd"]
        for foreseen in (max(0.0, tc["foreseen"]), 0.3):
            estimates = world(rng, values, bias=0.0, foreseen=foreseen, ahead_sd=ahead_sd)
            table = grid(values, estimates, other_chips=2)
            out += _table(table, f"Triple Captain on {len(halves)} real past half-seasons "
                                 f"(weekly best captain forecast {halves.mean():.2f} ± "
                                 f"{halves.std():.2f} sd; look-ahead foresees {foreseen:.1f}; "
                                 f"best possible {values.max(axis=1).mean():.2f})")
    out += ["## Reading (29 Dec 2026)", "",
            ("- The six-spare-weeks figure barely matters. Across each row the columns differ "
            "by 0.1 to 0.2 of a point per chip per half."),
            ("- The size of the margin matters a little more. For Triple Captain no margin was "
            "best or level in every world, worth 0.0 to 0.3 of a point. For Bench Boost it "
            "depends on whether later weeks really read high: if they do, no margin is best "
            "(+0.4); if they do not, the present margin is close to best and no margin costs 0.5."),
            ("- Bench Boost values for later weeks came in about 1.4 points above what the week "
            "was worth when it arrived, on seven weeks, with a wide margin of error. The likely "
            "cause is that a later week is valued with all fifteen fit, and doubts arrive with the week."),
            ("- No change made: the stakes are under half a point per chip and seven weeks cannot "
            "separate the two Bench Boost cases. Rerun once the second half has added ten weeks. "
            "Until then, read a later Bench Boost week as about a point lower than shown."), ""]
    REPORT.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
