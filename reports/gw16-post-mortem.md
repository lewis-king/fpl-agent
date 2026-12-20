# GW16 post-mortem and full audit

19 December 2026. Written while GW16 was still in play.

## Verdict

GW16 was bad luck in the picks and it exposed real faults in the system around them.

- **The picks were sound.** Every change to how we pick the XI, the captain or the bench that I could think of was tested on three past seasons. None beat what the model does now.
- **Five real holes were found and fixed.** None of them caused Barnes or Tavernier, but each one made the system less trustworthy than it should be.
- **The biggest hole was in how confident we sounded.** The model's averages are right. Its picture of the spread was badly wrong since 21 October: it said our best players blank 9% of the time when the real figure is 40%.

## What happened

| Player | Role | Points | Model forecast |
|---|---|---|---|
| Barnes | Bench 2 | 18 | 3.98 |
| Tavernier | Triple Captain | 3 (9 with the chip) | 6.33 |
| Calvert-Lewin | Starter | 11 | 4.73 |

Brentford v Newcastle, minute by minute:

| Minute | Event |
|---|---|
| 4 | Brentford score. 1-0 |
| 31 | Brentford's goalkeeper is sent off |
| 34 | Barnes scores the free kick |
| 47, 51, 57 | Newcastle score three more. Barnes gets one and an assist |

The model expected Newcastle to score about one goal. Until the red card that was on course. All four Newcastle goals came against ten men.

## Your questions, tested

### "We bench players after a couple of poor weeks"

Barnes was benched for the fixture, with his form numbers almost unchanged. He was 0.39 points behind Isak for the last place.

Test on past seasons: 5,940 squad-weeks across 99 Gameweeks, picking an XI from realistic 15-man squads.

| How the XI is picked | Points a week against the model |
|---|---|
| Model forecast (what we do) | 0 |
| Trust the forecast's weekly swings 25% less | -0.05 |
| Trust them half as much | -0.36 |
| Ignore fixtures, play your best eleven every week | **-2.0** |
| Play whoever scored most recently | **-2.5** |
| Perfect hindsight | +14.6 |

Rotating by forecast is worth about two points a week over a settled XI. Damping it loses points. The last row matters too: hindsight beats the best possible process by 14.6 points every week, so it will always look as if points were left behind.

How often does a benched player haul? In those squads someone on the bench scored 10 or more in **15% of weeks**, and 15 or more in **3%**. Barnes was the once-a-season case.

### "We buy players after they do well"

True on the surface: players we bought averaged 5.5 points over their previous three weeks, players we sold 4.2. But the forecasts do not overrate form.

| Check | Past seasons (8,190 forecasts) | This season (1,514) |
|---|---|---|
| One forecast point is worth | 1.00 ± 0.17 actual points | 0.96 ± 0.36 |
| Extra weight recent points deserve | 0.03 ± 0.05 | none found |
| Hot players: forecast v actual | 4.04 v 4.22 | 3.88 v 4.12 |
| Cold players: forecast v actual | 3.61 v 3.57 | 3.53 v 3.27 |

Our 20 transfers this season beat keeping the sold player by 1.2 points a week each over the next four Gameweeks (± 1.4, so positive but not proven).

Correction: earlier today I said the model exaggerates gaps between players by about 15%. That came from eight weeks of data. With all fifteen weeks and three past seasons it does not hold. I withdraw it.

### "Calvert-Lewin should have been captain, with the vice as cover"

The model did not avoid him for the injury doubt. Two lineup sources had him starting, so it rated him 94% to play. It simply rated Tavernier higher: 6.7 points if he plays against 5.1 for Calvert-Lewin, because Bournemouth at home to Coventry was the best attacking fixture of the week. Across every player in the game, Tavernier was the second-best captain forecast behind Haaland.

Your idea is a fair one, so I tested it on past seasons:

| Captain rule | Captain points a week against the model |
|---|---|
| Highest forecast (what we do) | 0 |
| Best player if he plays, vice as cover | -0.03 |
| Best after valuing the vice as cover | -0.04 |
| Best attacker only | -0.01 |
| Best player, ignoring the fixture | -0.45 |
| Best forward | -1.00 |

No rule beats the plain forecast. You are right on one detail: doubtful players who play nearly always start. Of 28 players flagged 75% this season, 71% played and almost all of those reached 60 minutes. The model already prices that.

What a captain forecast means in real results:

| Captain forecast | Actual average | Blanks (3 or fewer) | Hauls (10+) |
|---|---|---|---|
| 5 to 6 | 6.2 | 45% | 26% |
| 6 to 7 | 6.4 | 40% | 24% |
| 8 or more | 10.6 | 11% | 52% |

Tavernier at 6.3 blanks four times in ten. That is the bet we made. A forecast of 8 or more is a different class of bet, and it turns up only two or three times a season.

### "We didn't play Bench Boost"

Before the deadline: Triple Captain now and Bench Boost in GW19 came to about 19.0 points. Bench Boost now and Triple Captain later came to about 17.1. The model and I both chose the first. It lost to an 18-point bench player, which no forecast sees coming.

## Holes found and fixed

| # | Hole | Effect | Fix |
|---|---|---|---|
| 1 | Spread of scores wrong since 21 Oct. A weekly data rebuild silently switched off the better model | Blank chance for top players shown as 9%, really 40%. Haul chance 11%, really 19%. Every probability I quoted you was too confident | Restored the better model. Its numbers: 52% and 17% |
| 2 | Chips held too long near the reset (found Friday) | Triple Captain pushed back three weeks running | Waiting margin now shrinks to zero as the reset nears |
| 3 | App could not plan once Triple Captain or Bench Boost was active | A last-minute rerun after activating a chip failed | Any single active chip is now planned as played |
| 4 | Gameweek review broken since GW11 by late-registered academy players | No automatic look-back for five weeks | Review accepts late registrations again |
| 5 | Close calls were never shown | You could not tell a coin flip from a clear pick | Weekly output now lists every captain and lineup choice within 0.5 points |
| 6 | Sync showed "picks must be a list" while signing in again | Looked like a broken sync | Says the session expired and to retry in a minute |

All six have tests. Hole 1 is the one that matters most. The averages that drive the picks were unaffected, so it did not cost points. It cost honesty: a 6.3-point captain was presented as a safe bet.

## Tested and rejected

| Idea | Result on past seasons | Decision |
|---|---|---|
| Damp weekly forecast swings | -0.05 to -2.0 points a week | Reject |
| Shrink gaps between players | Forecast slope is 1.00 | Reject |
| Correct forecasts by position | +0.29 one season, -0.16 the next | Reject, unstable |
| Captain with vice as cover | -0.04 a week | Reject |
| Give recent form more or less weight | 0.03 ± 0.05 | Reject |

## Season scorecard

| | |
|---|---|
| Against the average manager | +80 points over 15 Gameweeks |
| GW8 to GW15 | 61.0 a week against an average of 46.8 |
| Overall rank | 7.96m after GW1, 1.87m after GW15 |
| Team goal forecasts | Accurate across 160 team-matches |
| Injury flags | 75% flag: model 76%, actual 71% |

## What changes from next week

1. **Close calls in every weekly run.** Coin flips are labelled before the deadline.
2. **Honest odds.** When I name a captain you get his real blank and haul chances.
3. **A weekly health report**, `reports/forecast-health.md`, built by `scripts/forecast_health.py`. It reruns today's checks on the season so far and flags anything that drifts.
4. **Chips in the second half.** Triple Captain is worth about 6 points on a 6-point captain and over 10 on an 8-point one. Next half the aim is to hold it for a week with an 8+ forecast, usually a double Gameweek, and to own that player in time.

## Second pass, 20 December

Lewis asked for more work wherever it would make the decisions better. Three things came out of it.

### 1. The simulated odds were overconfident (fixed)

The "chance of beating" figure, and the gate that approves a points hit, come from simulated worlds. Half the weight sat on a simulator that squeezed every player's score towards his forecast. It kept the average right and got the spread badly wrong.

Tested on 2024-25 and 2025-26, calibrated only on earlier seasons:

| Check | Old simulator | New simulator | Reality |
|---|---:|---:|---:|
| Blank chance, forecast 5.5+ | 0% | 35% | 36% |
| Haul chance, forecast 5.5+ | 4% | 23% | 22% |
| Blank chance, forecast 4.5 to 5.5 | 1% | 46% | 46% |
| "A outscores B" quoted at about 75% | came true 60% | came true 75% | |
| "A outscores B" quoted at about 65% | came true 56% | came true 64% | |
| An eleven's total inside its 80% range | 49% | 85% | 80% |

This season the old figure read 74% to 91% for our transfers, where the two match-based simulators said 57% to 68%. The GW17 transfer now reads 57% on all three.

The same test exposed a flaw in the score-spread model restored on 19 December. It gave a six-point midfielder a 5% chance of 20 or more points (real rate 0.5%) and so too many blanks. The replacement takes its shape from past players with a similar forecast. Yesterday's "47% blank, 22% haul" for a six-point captain should have read about 35% and 22%.

Picks are chosen on averages, which did not change. What changes is the odds you are shown and how easily a hit is approved.

### 2. Where the gap to the top managers comes from

Compared with 100 managers ranked around 1,000 and 5,000 (`reports/field-gap.md`). They are ranked high partly through luck, so this flatters them.

| | Us | Them |
|---|---:|---:|
| GW1 to GW7 | 382 | 532 |
| GW8 to GW15 | 484 | 484 |
| Captain's extra points, GW8 to GW15 | 71 | 47 |

- **The whole gap was made in the first seven weeks**, before the October forecast corrections. Since then we have matched them week for week.
- **Haaland is their biggest single gain on us**, 85 points over 13 starts. The model has never rated him worth £15.9m.
- **Should we just captain Haaland?** Tested as "captain the most expensive player" on three past seasons: the model's captain scored about one point a week more in every season (-0.84, -1.45, -0.84).
- **Does the model underrate the most expensive players?** For players at £12m or more it was 0.8 points a week low over three seasons (185 forecasts, margin of error 0.75), and 1.3 low on Haaland this season. It was 1.1 and 1.5 low in two seasons and 0.2 high in the third. That is suggestive and too thin to act on. It is now a watch item.
- **Bench points:** we leave 14 a week on the bench against their 11, with benches that cost about the same.

### 3. Smaller fixes

- A played chip no longer appears under "future windows" (Triple Captain was still listed).
- When a price change blocks the first sync, the message now says so and what to do.

## Still open

- Ten older tests fail in the pre-season screenshot screens. They read live data files, so they drift as the season moves. They do not touch weekly decisions.
- The six-week figure in the chip waiting margin is a judgement. Past seasons hold only one forecast per player per week, so a proper test needs forecasts for later weeks as well. It matters again from GW20.
- The £12m+ under-forecast above.

## How to rerun

- `PYTHONPATH=src .venv/bin/python scripts/research_lineup_swing.py` for the past-season tests.
- `.venv/bin/python scripts/forecast_health.py --entry-id <id>` for this season's health report.
- `PYTHONPATH=src .venv/bin/python scripts/research_simulator_spread.py` for the simulated-odds test.
- `.venv/bin/python scripts/field_gap.py --entry-id <id>` for the gap to high-ranked managers.
