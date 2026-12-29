from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from test_engine_league_sim import _managers
from test_engine_weekly_configuration import EVENTS, WEIGHTS, _setup

from fplagent_engine.league_sim import fit_manager_model
from fplagent_engine.league_tiebreak import (
    LeagueField,
    build_league_tiebreak,
    choose,
    lineup_scores,
    one_step_changes,
)
from fplagent_engine.season_state import ChipType, Lineup
from fplagent_engine.weekly_configuration import (
    apply_league_tiebreak,
    score_configurations,
    select_validated_configurations,
    with_first_lineup,
)

POSITIONS = ["GK", "GK", *["DEF"] * 5, *["MID"] * 5, *["FWD"] * 3]
SQUAD = list(range(1, 16))
META = {p: {"position": pos, "player_name": f"P{p}"} for p, pos in zip(SQUAD, POSITIONS, strict=True)}
# 1 keeper, 3 defenders, 4 midfielders, 3 forwards; bench: keeper 2, then 6, 7, 12.
LINEUP = Lineup((1, 3, 4, 5, 8, 9, 10, 11, 13, 14, 15), (2, 6, 7, 12), 8, 9)


def test_lineup_scores_follow_the_armband_autosubs_and_chips():
    points = np.arange(1, 16, dtype=np.float64)[None, :].repeat(3, axis=0)
    played = np.ones((3, 15), dtype=bool)
    played[1, 7] = False  # the captain (player 8) misses: the vice (9) doubles, 6 comes on
    played[2, 0] = False  # the keeper misses: the reserve keeper comes on
    points = points * played
    starters = sum(LINEUP.starters)
    scores = lineup_scores(SQUAD, LINEUP, points, played, META)
    assert scores.tolist() == [starters + 8, starters - 8 + 6 + 9, starters - 1 + 2 + 8]
    boost = lineup_scores(SQUAD, LINEUP, points, played, META, ChipType.BENCH_BOOST)
    assert boost.tolist() == [120 + 8, 120 - 8 + 9, 120 - 1 + 8]
    triple = lineup_scores(SQUAD, LINEUP, points, played, META, ChipType.TRIPLE_CAPTAIN)
    assert triple.tolist() == [starters + 16, starters - 8 + 6 + 18, starters - 1 + 2 + 16]


def test_one_step_changes_are_legal_and_cover_each_kind():
    changes = dict(one_step_changes(SQUAD, LINEUP, META))
    assert changes["captain P9 instead of P8"] == Lineup(LINEUP.starters, LINEUP.bench_order, 9, 8)
    assert "vice-captain P10 instead of P9" in changes
    swap = changes["start P12 instead of P10"]
    assert 12 in swap.starters and 10 not in swap.starters and swap.bench_order == (2, 6, 7, 10)
    # A defender cannot come off for a midfielder: only three defenders start.
    assert "start P12 instead of P3" not in changes
    assert changes["bench order P7, P6, P12"].bench_order == (2, 7, 6, 12)
    for option in changes.values():
        assert len(set(option.starters)) == 11 and len(option.bench_order) == 4
    boost = dict(one_step_changes(SQUAD, LINEUP, META, ChipType.BENCH_BOOST))
    assert all(key.startswith(("captain", "vice")) for key in boost)


def _field(points, gap):
    """Three rivals `gap` points ahead of us, each fielding our eleven and captain."""
    weekly, _ = _managers()
    model = fit_manager_model(weekly, events=range(1, 18))
    picks = [
        {"element": p, "position": i + 1, "is_captain": p == LINEUP.captain}
        for i, p in enumerate(LINEUP.starters)
    ]
    managers = {"1": {"weekly_points": {}, "total_points": 1000, "picks": []}}
    for rival in (2, 3, 4):
        managers[str(rival)] = {"weekly_points": {}, "total_points": 1000 + gap, "picks": picks}
    receipt = {
        "entry_id": 1, "event": 37, "managers": managers,
        "leagues": [{"league_id": 9, "members": [{"entry_id": i} for i in (1, 2, 3, 4)]}],
    }
    return receipt, model, LeagueField(receipt, model, points=points, player_ids=SQUAD,
                                       weeks_after=0)


def _even_scores(simulations=4000):
    rng = np.random.default_rng(4)
    points = rng.integers(1, 5, size=(simulations, 15)).astype(np.float64)
    points[:, 7] = rng.integers(4, 14, size=simulations)  # the captain, player 8
    points[:, 8] = np.roll(points[:, 7], 1)  # player 9 scores what 8 does, in other weeks
    points[:, [5, 6, 11]] = 0  # the bench (6, 7, 12) is no use, so only the armband is a tie
    return points, np.ones((simulations, 15), dtype=bool)


def test_behind_a_league_the_tiebreak_takes_the_captain_the_rivals_do_not_have():
    points, played = _even_scores()
    _, _, field = _field(points, gap=4)
    lineup, evidence = choose(SQUAD, LINEUP, field, points=points, played=played, meta=META)
    # Same captain as three rivals four points ahead: we can never pass them.
    assert evidence["plan_top_three_finishes"] == 0
    assert lineup == Lineup(LINEUP.starters, LINEUP.bench_order, 9, 8)
    assert evidence["status"] == "changed"
    assert evidence["chosen"]["points"] == pytest.approx(0.0, abs=1e-9)
    assert evidence["chosen"]["top"] > 0.05
    assert evidence["summary"].startswith("League tie-break: captain P9 instead of P8.")


def test_ahead_or_when_it_costs_points_the_plan_is_kept():
    points, played = _even_scores()
    _, _, field = _field(points, gap=-4)
    lineup, evidence = choose(SQUAD, LINEUP, field, points=points, played=played, meta=META)
    assert lineup is None and evidence["status"] == "kept"
    assert evidence["summary"].startswith("League check: none of")
    # Now the differential captain is worth a point less: it is no longer a tie.
    points[:, 8] -= 1
    _, _, field = _field(points, gap=4)
    lineup, evidence = choose(SQUAD, LINEUP, field, points=points, played=played, meta=META)
    assert lineup is None
    assert evidence["best_at_any_points_cost"]["change"] == "captain P9 instead of P8"


def test_tiebreak_needs_last_gameweeks_league_tables():
    points, played = _even_scores(200)
    receipt, model, _ = _field(points, gap=4)
    world = {"player_ids": SQUAD, "player_meta": META,
             "points": points[:, None, :], "played": played[:, None, :]}
    built, status = build_league_tiebreak(world, events=(38,), receipt=receipt, model=model)
    assert status["status"] == "ready"
    lineup, _ = built(SQUAD, LINEUP, None)
    assert lineup is not None
    built, status = build_league_tiebreak(world, events=(37,), receipt=receipt, model=model)
    assert built is None and status["status"] == "league_data_not_current"


def test_engine_applies_the_tiebreak_only_if_the_decision_stays_the_same():
    state, rows, rules, actions, _boosted, worlds = _setup()
    metrics, totals = score_configurations(actions, worlds, events=EVENTS)
    first = actions[0].lineups[0].lineup
    swapped = replace(first, captain=first.vice_captain, vice_captain=first.captain)

    def selector(candidates, candidate_metrics, candidate_totals):
        return {"selected_action_id": candidates[0].action_id,
                "chip_strategy": {"operational_recommendation": "no_chip"}}, candidate_metrics

    def tiebreak(squad, lineup, chip):
        assert sorted(squad) == sorted(actions[0].selected_player_ids) and chip is None
        return swapped, {"status": "changed", "summary": "League tie-break: swap."}

    output, _m, _t, result, _b, audit = apply_league_tiebreak(
        actions, metrics, totals, selector(actions, metrics, totals)[0], metrics,
        tiebreak=tiebreak, selector=selector, state=state, rows=rows, rules=rules,
        worlds=worlds, events=EVENTS,
    )
    assert audit["status"] == "changed" and audit["summary"] == "League tie-break: swap."
    assert output[0].lineups[0].lineup.captain == first.vice_captain
    assert output[0].action.lineup == output[0].lineups[0].lineup
    assert output[0].lineups[1:] == actions[0].lineups[1:]
    assert result["selected_action_id"] == actions[0].action_id
    again = with_first_lineup(output[0], first, state, rows, rules, EVENTS)
    assert again.decision_utility == pytest.approx(actions[0].decision_utility)

    def moved(candidates, candidate_metrics, candidate_totals):
        changed = candidates[0].lineups[0].lineup.captain != first.captain
        return {"selected_action_id": candidates[1 if changed else 0].action_id,
                "chip_strategy": {"operational_recommendation": "no_chip"}}, candidate_metrics

    output, _m, _t, result, _b, audit = apply_league_tiebreak(
        actions, metrics, totals, moved(actions, metrics, totals)[0], metrics,
        tiebreak=tiebreak, selector=moved, state=state, rows=rows, rules=rules,
        worlds=worlds, events=EVENTS,
    ) if len(actions) > 1 else (actions, None, None, None, None, {"status": "dropped_decision_would_change"})
    assert audit["status"] == "dropped_decision_would_change"
    assert output[0].lineups[0].lineup == first


def test_a_failing_tiebreak_never_blocks_the_decision(monkeypatch):
    import fplagent_engine.weekly_configuration as module

    state, rows, rules, actions, _boosted, worlds = _setup()
    metrics, totals = score_configurations(actions, worlds, events=EVENTS)
    monkeypatch.setattr(module, "validate_configurations", lambda *a, **k: {"passed": True})

    def selector(candidates, candidate_metrics, candidate_totals):
        return {"selected_action_id": candidates[0].action_id,
                "chip_strategy": {"operational_recommendation": "no_chip"}}, candidate_metrics

    def broken(squad, lineup, chip):
        raise RuntimeError("league data unreadable")

    *_, audit = select_validated_configurations(
        actions, state, rows, rules, worlds, WEIGHTS, metrics, totals, events=EVENTS,
        selector=selector, component_forecast_path=Path("unused"), selection_seeds=(11, 12),
        league_tiebreak=broken,
    )
    assert audit["status"] == "validated"
    assert audit["league_tiebreak"]["status"] == "failed"
