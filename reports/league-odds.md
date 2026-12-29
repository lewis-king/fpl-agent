# League odds: are they right, and what is risk worth?

Sample: 193 real private mini-leagues of 5 to 40 managers (2577 managers), this season to GW17. Made by `scripts/research_league_odds.py`.

## 1. Quoted chance of a top-three finish against what happened

### Standing at GW5, 12 Gameweeks to go (2818 managers)

| Quoted chance | Managers | Average quote | Finished top three |
|---|---|---|---|
| 0% to 2% | 542 | 0.7% | 0.6% |
| 2% to 5% | 384 | 3.4% | 1.8% |
| 5% to 10% | 362 | 7.2% | 6.1% |
| 10% to 20% | 518 | 14.5% | 12.9% |
| 20% to 40% | 526 | 28.9% | 30.2% |
| 40% to 60% | 276 | 48.7% | 50.0% |
| 60% to 80% | 142 | 68.3% | 75.4% |
| 80% to 95% | 58 | 86.8% | 87.9% |
| 95% to 100% | 10 | 97.2% | 100.0% |

Error score (lower is better): simulator 0.1053, "the current top three stay there" 0.1632. Fitted from GW1 to GW5: managers' true levels differ by 3.7 points a week, weekly luck is 12.9.

Managers who were chasing, by points a week they needed to gain on third place:

| Needed a week | Managers | Average quote | Finished top three |
|---|---|---|---|
| 2 to 4 | 721 | 9.6% | 8.9% |
| 4 to 6 | 499 | 2.9% | 1.6% |
| 6 to more | 353 | 0.4% | 0.3% |

### Standing at GW8, 9 Gameweeks to go (2818 managers)

| Quoted chance | Managers | Average quote | Finished top three |
|---|---|---|---|
| 0% to 2% | 1019 | 0.4% | 0.3% |
| 2% to 5% | 265 | 3.4% | 1.9% |
| 5% to 10% | 299 | 7.3% | 7.4% |
| 10% to 20% | 310 | 14.7% | 15.2% |
| 20% to 40% | 359 | 28.9% | 28.1% |
| 40% to 60% | 250 | 49.5% | 49.6% |
| 60% to 80% | 169 | 70.9% | 74.6% |
| 80% to 95% | 102 | 87.3% | 89.2% |
| 95% to 100% | 45 | 97.9% | 100.0% |

Error score (lower is better): simulator 0.0857, "the current top three stay there" 0.1256. Fitted from GW1 to GW8: managers' true levels differ by 4.2 points a week, weekly luck is 12.3.

Managers who were chasing, by points a week they needed to gain on third place:

| Needed a week | Managers | Average quote | Finished top three |
|---|---|---|---|
| 2 to 4 | 414 | 14.5% | 13.3% |
| 4 to 6 | 396 | 5.8% | 5.6% |
| 6 to more | 1105 | 0.7% | 0.5% |

### Standing at GW11, 6 Gameweeks to go (2818 managers)

| Quoted chance | Managers | Average quote | Finished top three |
|---|---|---|---|
| 0% to 2% | 1330 | 0.3% | 0.2% |
| 2% to 5% | 234 | 3.4% | 3.4% |
| 5% to 10% | 194 | 7.3% | 7.2% |
| 10% to 20% | 202 | 14.4% | 16.8% |
| 20% to 40% | 268 | 29.1% | 31.0% |
| 40% to 60% | 194 | 50.0% | 42.8% |
| 60% to 80% | 155 | 70.2% | 72.3% |
| 80% to 95% | 132 | 87.4% | 91.7% |
| 95% to 100% | 109 | 98.5% | 97.2% |

Error score (lower is better): simulator 0.0714, "the current top three stay there" 0.1153. Fitted from GW1 to GW11: managers' true levels differ by 4.1 points a week, weekly luck is 11.7.

Managers who were chasing, by points a week they needed to gain on third place:

| Needed a week | Managers | Average quote | Finished top three |
|---|---|---|---|
| 2 to 4 | 213 | 22.8% | 27.2% |
| 4 to 6 | 222 | 11.8% | 10.4% |
| 6 to more | 1673 | 1.2% | 1.5% |

## 2. Our leagues after GW17, 21 Gameweeks to go

| League size | Rank | Behind first | Behind third | Win | Top three |
|---|---|---|---|---|---|
| 6 | 2 | 5 | 0 | 37.8% | 90.8% |
| 25 | 20 | 114 | 93 | 0.1% | 0.9% |
| 3 | 2 | 160 | 0 | 0.2% | 100.0% |
| 18 | 9 | 163 | 79 | 0.1% | 3.4% |
| 29 | 23 | 160 | 125 | 0.0% | 0.0% |
| 30 | 16 | 128 | 95 | 0.1% | 1.0% |

## 3. What a riskier strategy is worth

Expected number of our leagues finished in the top three. Rows give up expected points every week; columns add swing of our own (standard deviation, points a week).

| Given up a week | swing +0 | swing +4 | swing +8 | swing +12 |
|---|---|---|---|---|
| -0.0 | 1.96 | 1.96 | 1.97 | 1.99 |
| 0.5 | 1.93 | 1.93 | 1.93 | 1.94 |
| 1.0 | 1.89 | 1.89 | 1.89 | 1.90 |
| 2.0 | 1.83 | 1.82 | 1.82 | 1.82 |

Expected number of leagues won, same layout:

| Given up a week | swing +0 | swing +4 | swing +8 | swing +12 |
|---|---|---|---|---|
| -0.0 | 0.38 | 0.39 | 0.40 | 0.41 |
| 0.5 | 0.34 | 0.35 | 0.35 | 0.37 |
| 1.0 | 0.30 | 0.31 | 0.32 | 0.33 |
| 2.0 | 0.23 | 0.24 | 0.25 | 0.26 |

## 4. What a chip week was worth this season

2513 managers. Points in the chip week above the manager's own usual week. Every rival gets the same chips again from GW20.

| Chip | Times played | Average | Best one in ten | Best one in fifty |
|---|---|---|---|---|
| Triple Captain | 1541 | +6.6 | +22 | +31 |
| Bench Boost | 1438 | +11.9 | +27 | +38 |
| Free Hit | 1019 | +2.5 | +16 | +24 |
| Wildcard | 1634 | -0.1 | +14 | +22 |

## 5. Does recent form count for more?

2531 managers. Predicting GW12 to GW17 from GW1 to GW5 (early) and GW6 to GW11 (recent): a point a week of early lead carried 0.28 forward, a point of recent lead 0.35. Recent weeks count for a little more, and neither carries forward in full.
