# Gameweek 14 prospective decision scorecard

Decision: **A-83419e1d16-1**. Realized rank: **9 of 16**.

| Rank | Action | Route | Gross | Incremental cost | Decision net | Δ roll |
| ---: | --- | --- | ---: | ---: | ---: | ---: |
| 1 | A-3a89f0d0df-2 | paid_transfer | 79.0 | 4 | 75.0 | +2.0 |
| 2 | A-5b3b6cedce-1 | one_free_transfer | 73.0 | 0 | 73.0 | +0.0 |
| 3 | A-6c7d0f6c02-1 | one_free_transfer | 73.0 | 0 | 73.0 | +0.0 |
| 4 | A-87a62a17e5-1 | one_free_transfer | 73.0 | 0 | 73.0 | +0.0 |
| 5 | A-9f0531f458-0 | roll | 73.0 | 0 | 73.0 | +0.0 |
| 6 | A-a2d52f276a-1 | one_free_transfer | 73.0 | 0 | 73.0 | +0.0 |
| 7 | A-c429e83877-1 | one_free_transfer | 73.0 | 0 | 73.0 | +0.0 |
| 8 | A-748fa73574-1 | one_free_transfer | 72.0 | 0 | 72.0 | -1.0 |
| 9 | A-83419e1d16-1 | one_free_transfer | 72.0 | 0 | 72.0 | -1.0 |
| 10 | A-1b7783b7f3-3 | paid_transfer | 79.0 | 8 | 71.0 | -2.0 |
| 11 | A-a121884279-2 | paid_transfer | 73.0 | 4 | 69.0 | -4.0 |
| 12 | A-cdfcddfd07-2 | paid_transfer | 73.0 | 4 | 69.0 | -4.0 |
| 13 | A-fdfe44e765-2 | paid_transfer | 73.0 | 4 | 69.0 | -4.0 |
| 14 | A-50dc3537b1-3 | paid_transfer | 76.0 | 8 | 68.0 | -5.0 |
| 15 | A-1f83fce0c1-3 | paid_transfer | 73.0 | 8 | 65.0 | -8.0 |
| 16 | A-4ca1b41ce0-3 | paid_transfer | 73.0 | 8 | 65.0 | -8.0 |

## Selected action

- Realized net difference to roll: -1.0
- Realized opportunity cost to the best considered action: 3.0
- Projected event net points: 59.62
- Realized event net points: 72.0

## Attribution diagnostics

- Best-considered action regret: 3.0 points
- Hindsight XI/captain upper-bound regret: 3.0 points
- Captain regret within the frozen XI: 0.0 points
- Player expected-points MAE: 2.893; appearance Brier: 0.035

This is prospective process evidence, not permission to fit the next model to one noisy Gameweek. Aggregate frozen receipts before changing a forecast or policy.

## Frozen chip counterfactuals

| Chip | Parent route | Chip-only gain | Event net gain vs selected route |
| --- | --- | ---: | ---: |
| triple_captain | A-748fa73574-1 | +16.0 | +16.0 |
| bench_boost | A-3a89f0d0df-2 | +11.0 | +14.0 |

Actual immediate uplift compares each frozen chip-and-transfer route's event net points with the selected ordinary route. Chip-only uplift compares BB/TC with its own no-chip parent, including autosub displacement. Projected policy uplift may span the full decision horizon and is not a like-for-like event forecast. Wildcard persistence and chip retention cannot be judged from one event.
