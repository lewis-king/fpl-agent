import numpy as np
import pytest

from fplagent_engine.league_sim import fit_manager_model, league_chances, simulate_league


def _managers(count=200, weeks=17, skill_sd=4.0, luck_sd=12.0, seed=1):
    rng = np.random.default_rng(seed)
    skill = rng.normal(0, skill_sd, count)
    return {
        index: {
            event: round(55 + skill[index] + rng.normal(0, luck_sd))
            for event in range(1, weeks + 1)
        }
        for index in range(count)
    }, skill


def test_fit_recovers_how_much_is_manager_and_how_much_is_luck():
    weekly, _ = _managers(count=2000)
    model = fit_manager_model(weekly, events=range(1, 18))
    assert model.skill_variance ** 0.5 == pytest.approx(4.0, abs=0.5)
    assert model.luck_variance ** 0.5 == pytest.approx(12.0, abs=0.5)
    # A 17-week lead is part luck, so only some of it is carried forward.
    assert 0.5 < model.shrink(17) < 0.8
    assert model.shrink(0) == 0.0


def test_level_pulls_a_hot_run_towards_the_average():
    weekly, _ = _managers()
    model = fit_manager_model(weekly, events=range(1, 18))
    hot = {event: int(model.week_means[event] + 10) for event in range(1, 18)}
    level, sd = model.level(hot)
    assert 0 < level < 10
    assert sd > 0


def test_equal_managers_share_the_places_and_a_lead_helps():
    weekly, _ = _managers()
    model = fit_manager_model(weekly, events=range(1, 18))
    places = simulate_league([900] * 5, [0] * 5, [0] * 5, weeks_left=10, model=model,
                             simulations=4000, seed=3)
    assert (places == 1).mean(axis=0) == pytest.approx([0.2] * 5, abs=0.03)
    assert sorted(places[0]) == [1, 2, 3, 4, 5]
    ahead = simulate_league([1000, 900, 900], [0] * 3, [0] * 3, weeks_left=10, model=model,
                            simulations=4000, seed=3)
    assert (ahead[:, 0] == 1).mean() > 0.9
    done = simulate_league([900, 950, 800], [0] * 3, [0] * 3, weeks_left=0, model=model,
                           simulations=10)
    assert (done == [2, 1, 3]).all()


def test_swing_helps_a_chaser_and_hurts_a_leader():
    weekly, _ = _managers()
    model = fit_manager_model(weekly, events=range(1, 18))

    def league(points):
        members = [{"entry_id": 1}] + [{"entry_id": i} for i in range(2, 12)]
        managers = {
            str(i): {"weekly_points": {}, "total_points": 1000} for i in range(2, 12)
        }
        managers["1"] = {"weekly_points": {}, "total_points": points}
        return {"league_id": 9, "members": members}, managers

    def top(points, swing):
        table, managers = league(points)
        return league_chances(table, managers, entry_id=1, model=model, weeks_left=20,
                              simulations=6000, seed=5, my_extra_sd=swing)["top"]

    assert top(880, 10.0) > top(880, 0.0)
    assert top(1120, 10.0) < top(1120, 0.0)


def test_report_lines_and_saved_model(tmp_path):
    from fplagent_engine.league_report import league_lines, league_odds
    from fplagent_engine.league_sim import load_manager_model

    weekly, _ = _managers()
    model = fit_manager_model(weekly, events=range(1, 18))
    model.save(tmp_path / "model.json")
    loaded = load_manager_model(tmp_path / "model.json")
    assert loaded.luck_variance == pytest.approx(model.luck_variance, abs=0.01)

    def record(points):
        return {"weekly_points": {str(e): points // 17 for e in range(1, 18)},
                "total_points": points}

    receipt = {
        "entry_id": 1, "event": 17,
        "managers": {"1": record(900), "2": record(1000), "3": record(990), "4": record(980),
                     "5": record(700)},
        "leagues": [{"league_id": 5, "name": "Work", "members": [
            {"entry_id": i} for i in (1, 2, 3, 4, 5)]}],
    }
    odds = league_odds(receipt, model=loaded, simulations=2000)
    row = odds["leagues"][0]
    assert (row["rank"], row["gap_to_first"], row["gap_to_top"]) == (4, 100, 80)
    assert 0 <= row["win"] <= row["top"] < 0.5
    lines = league_lines(odds, {"leagues": [{"league_id": 5, "top": 0.9}]})
    assert lines[0] == "*Your leagues after GW17*"
    assert lines[1].startswith("Work: 4th of 5, 80 behind 3rd. Chance: top 3 ")
    assert "(top 3 was 90%)" in lines[1]
