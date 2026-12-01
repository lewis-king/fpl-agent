from datetime import UTC, datetime

from fplagent_data.all_competitions import match_rows


def _event(event_id, status, home, away):
    return {
        "id": event_id,
        "date": "2026-12-09T20:00Z",
        "status": {"type": {"name": status}},
        "competitions": [{"competitors": [
            {"homeAway": "home", "team": {"displayName": home}},
            {"homeAway": "away", "team": {"displayName": away}},
        ]}],
    }


def test_match_rows_keep_mapped_clubs_and_skip_unplayed_matches() -> None:
    payload = {"events": [
        _event("1", "STATUS_SCHEDULED", "Liverpool", "FC Porto"),
        _event("2", "STATUS_POSTPONED", "Arsenal", "Real Madrid"),
        _event("3", "STATUS_FULL_TIME", "Tottenham Hotspur", "AFC Bournemouth"),
    ]}

    rows = list(match_rows(payload, "uefa.champions"))

    assert [(r["team_name"], r["home"], r["opponent_name"]) for r in rows] == [
        ("Liverpool", True, "FC Porto"),
        ("Spurs", True, "AFC Bournemouth"),
        ("Bournemouth", False, "Tottenham Hotspur"),
    ]
    assert rows[0]["kickoff_time"] == datetime(2026, 12, 9, 20, 0, tzinfo=UTC)
    assert {r["competition"] for r in rows} == {"uefa.champions"}
