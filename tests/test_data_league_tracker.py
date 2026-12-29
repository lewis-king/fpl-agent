from fplagent_data import league_tracker


def test_a_live_gameweek_does_not_leak_into_the_last_final_one(monkeypatch):
    def week(event, points, total):
        return {"event": event, "points": points, "event_transfers_cost": 4,
                "total_points": total, "bank": event, "value": 1000 + event}

    history = {
        "current": [week(16, 50, 900), week(17, 60, 956), week(18, 9, 961)],
        "chips": [{"name": "3xc", "event": 16}, {"name": "bboost", "event": 18}],
    }
    monkeypatch.setattr(
        league_tracker, "public_get",
        lambda client, route, cache=None: history if route.endswith("history/") else {"picks": []},
    )

    record = league_tracker.manager_record(None, 7, 17)

    assert record["weekly_points"] == {16: 46, 17: 56}
    assert record["total_points"] == 956
    assert (record["bank"], record["squad_value"]) == (17, 1017)
    assert record["chips_used"] == [{"name": "3xc", "event": 16}]
