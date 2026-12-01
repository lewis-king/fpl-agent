# Gameweek 12 prospective decision scorecard

Decision: **A-9f0531f458-2**. Realized rank: **16 of 17**.

| Rank | Action | Route | Gross | Incremental cost | Decision net | Δ roll |
| ---: | --- | --- | ---: | ---: | ---: | ---: |
| 1 | A-c55cae1541-3 | paid_transfer | 61.0 | 4 | 57.0 | +10.0 |
| 2 | A-b8a97745d1-4 | paid_transfer | 63.0 | 8 | 55.0 | +8.0 |
| 3 | A-18b6e91c33-4 | paid_transfer | 61.0 | 8 | 53.0 | +6.0 |
| 4 | A-36d9bab551-4 | paid_transfer | 61.0 | 8 | 53.0 | +6.0 |
| 5 | A-29250d8b95-3 | paid_transfer | 52.0 | 4 | 48.0 | +1.0 |
| 6 | A-c429e83877-1 | one_free_transfer | 48.0 | 0 | 48.0 | +1.0 |
| 7 | A-5b3b6cedce-2 | multi_free_transfer | 47.0 | 0 | 47.0 | +0.0 |
| 8 | A-791cc346ff-3 | paid_transfer | 51.0 | 4 | 47.0 | +0.0 |
| 9 | A-99dd854700-1 | one_free_transfer | 47.0 | 0 | 47.0 | +0.0 |
| 10 | A-ba469111c6-0 | roll | 47.0 | 0 | 47.0 | +0.0 |
| 11 | A-877d71cfc8-1 | one_free_transfer | 46.0 | 0 | 46.0 | -1.0 |
| 12 | A-03daf11474-2 | multi_free_transfer | 44.0 | 0 | 44.0 | -3.0 |
| 13 | A-42feab932f-2 | multi_free_transfer | 44.0 | 0 | 44.0 | -3.0 |
| 14 | A-05740453c5-1 | one_free_transfer | 43.0 | 0 | 43.0 | -4.0 |
| 15 | A-169b8300c6-3 | paid_transfer | 47.0 | 4 | 43.0 | -4.0 |
| 16 | A-9f0531f458-2 | multi_free_transfer | 42.0 | 0 | 42.0 | -5.0 |
| 17 | A-6f29412703-4 | paid_transfer | 48.0 | 8 | 40.0 | -7.0 |

## Selected action

- Realized net difference to roll: -5.0
- Realized opportunity cost to the best considered action: 15.0
- Projected event net points: 54.97
- Realized event net points: 42.0

## Attribution diagnostics

- Best-considered action regret: 15.0 points
- Hindsight XI/captain upper-bound regret: 31.0 points
- Captain regret within the frozen XI: 6.0 points
- Player expected-points MAE: 2.683; appearance Brier: 0.002

This is prospective process evidence, not permission to fit the next model to one noisy Gameweek. Aggregate frozen receipts before changing a forecast or policy.

## Frozen chip counterfactuals

| Chip | Parent route | Chip-only gain | Event net gain vs selected route |
| --- | --- | ---: | ---: |
| triple_captain | A-9f0531f458-2 | +4.0 | +4.0 |
| bench_boost | A-9f0531f458-2 | +10.0 | +25.0 |
| free_hit | squad rebuild | n/a | +22.0 |

Actual immediate uplift compares each frozen chip-and-transfer route's event net points with the selected ordinary route. Chip-only uplift compares BB/TC with its own no-chip parent, including autosub displacement. Projected policy uplift may span the full decision horizon and is not a like-for-like event forecast. Wildcard persistence and chip retention cannot be judged from one event.
