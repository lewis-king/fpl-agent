from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fplagent_web.models import WorkspaceRefreshView, WorkspaceView
from fplagent_web.notifier import EARLY, NOW, TODAY, Notifier, build_plan, render, urgency

DEADLINE = datetime(2026, 12, 26, 11, tzinfo=UTC)
MIDDAY = datetime(2026, 12, 21, 12, tzinfo=UTC)


class App:
    """Stands in for the web app: a plan, a live FPL team and a clock."""

    def __init__(self, views, tmp_path, heartbeat=False):
        workspace, refresh, _ = views
        self.plan = workspace.model_dump(mode="json")
        self.plan["phase"]["decision_deadline"] = DEADLINE.isoformat()
        self.plan["phase"]["deadline"] = DEADLINE.isoformat()
        self.refresh = refresh.model_dump(mode="json")
        self.now = MIDDAY
        self.sent: list[str] = []
        self.calls: list[tuple[str, str]] = []
        self.connected = True
        self.delivers = True
        self.active_chip = None
        self.live_after_sync = None
        self.notifier = Notifier(
            api=self.api, send=self.send, active_chip=lambda _: self.active_chip,
            state_path=tmp_path / "notifier.json", clock=lambda: self.now,
            heartbeat=heartbeat,
        )
        self.owe_transfer()

    def api(self, method, path):
        self.calls.append((method, path))
        if path == "/api/v1/integrations/fpl":
            return {"status": "connected" if self.connected else "not_authenticated"}
        if path == "/api/v1/integrations/fpl/sync":
            if self.live_after_sync is not None:
                self.live_after_sync()
                self.live_after_sync = None
            return {"status": "synced", "manager_state_status": "ready"}
        if path == "/api/v1/workspace/refresh":
            return self.refresh
        return self.plan

    def send(self, text):
        if self.delivers:
            self.sent.append(text)
        return self.delivers

    def _players(self):
        return self.plan["squad"]["starters"] + self.plan["squad"]["bench"]

    def owe_transfer(self):
        """The live team still has the outgoing forward where Player 12 should be."""
        for player in self._players():
            if player["player_id"] == 12:
                player.update(player_id=99, name="Old forward")

    def make_transfer(self):
        for player in self._players():
            if player["player_id"] == 99:
                player.update(player_id=12, name="Player 12")

    def tick(self, **after):
        self.now += timedelta(**after)
        return self.notifier.tick()


def test_plan_lists_only_what_the_live_team_still_lacks(views, tmp_path):
    app = App(views, tmp_path)
    workspace = WorkspaceView.model_validate(app.plan)
    refresh = WorkspaceRefreshView.model_validate(app.refresh)

    owed = build_plan(workspace, refresh, active_chip=None, now=MIDDAY)
    assert owed.transfers == ("Transfer: sell Old forward, buy Player 12 (£6.0m)",)
    assert owed.captaincy is None  # The armband is already on the planned captain.
    assert owed.lineup[0] == "Start Player 12"
    assert not owed.squad_moved

    app.make_transfer()
    made = build_plan(
        WorkspaceView.model_validate(app.plan), refresh, active_chip=None, now=MIDDAY
    )
    assert made.todo == ()
    assert made.headline_key == owed.headline_key  # Same plan, now carried out.


def test_first_look_is_sent_once_then_silence_until_the_day_before(views, tmp_path):
    app = App(views, tmp_path)

    first = app.tick()
    assert "first look" in first and "sell Old forward, buy Player 12" in first
    assert "no rush yet" in first
    assert app.tick(hours=13) is None  # Nothing changed, so nothing is said.

    app.now = DEADLINE - timedelta(hours=23)
    day_before = app.tick()
    assert "reminder" in day_before and "DO THIS TODAY" in day_before
    assert "*Team*" in day_before  # The full team goes out with the reminder.

    app.now = DEADLINE - timedelta(hours=2)
    assert "DO THIS NOW" in app.tick()
    assert len(app.sent) == 3


def test_done_is_checked_against_fpl_before_it_is_believed(views, tmp_path):
    app = App(views, tmp_path)
    app.tick()

    early = app.notifier.answer("Done!")
    assert "not quite done" in early and "buy Player 12" in early

    app.live_after_sync = app.make_transfer
    confirmed = app.notifier.answer("done")
    assert "all set" in confirmed and "matches the plan" in confirmed
    app.now = DEADLINE - timedelta(hours=2)
    assert app.tick() is None  # Left alone, even at the deadline.


def test_making_the_changes_without_replying_also_ends_the_reminders(views, tmp_path):
    app = App(views, tmp_path)
    app.tick()
    app.make_transfer()

    assert "all set" in app.tick(hours=2)
    assert app.tick(hours=2) is None


def test_done_while_fpl_is_unreachable_is_checked_on_the_next_tick(views, tmp_path):
    app = App(views, tmp_path)
    app.tick()
    app.connected = False

    assert "can't confirm" in app.notifier.answer("done")

    app.connected = True
    app.make_transfer()
    assert "all set" in app.tick(minutes=5)


def test_skip_mutes_until_the_transfers_captain_or_chip_change(views, tmp_path):
    app = App(views, tmp_path)
    app.tick()

    assert "Muted for GW4" in app.notifier.answer("skip")
    app.now = DEADLINE - timedelta(hours=2)
    assert app.tick() is None

    selected = app.plan["decision"]["weekly"]["selected"]
    selected.update(captain_player_id=8, captain_name="Player 8",
                    vice_captain_player_id=7, vice_captain_name="Bruno Fernandes")
    for player in app.plan["decision"]["recommended_squad"]["starters"]:
        player["captain"], player["vice_captain"] = player["player_id"] == 8, player["player_id"] == 7
    app.plan["decision"]["captain"].update(captain_player_id=8, vice_captain_player_id=7)
    changed = app.tick(minutes=31)
    assert changed is not None and "Captain Player 8, vice-captain Bruno Fernandes" in changed


def test_overnight_is_quiet_unless_the_deadline_is_within_three_hours(views, tmp_path):
    app = App(views, tmp_path)
    app.now = datetime(2026, 12, 22, 2, tzinfo=UTC)
    assert app.tick() is None
    assert "first look" in app.tick(hours=6)

    late = App(views, tmp_path / "late")
    late.plan["phase"]["decision_deadline"] = datetime(2026, 12, 22, 4, tzinfo=UTC).isoformat()
    late.now = datetime(2026, 12, 22, 2, tzinfo=UTC)
    assert "DO THIS NOW" in late.tick()


def test_a_message_that_was_not_delivered_is_sent_again(views, tmp_path):
    app = App(views, tmp_path)
    app.delivers = False
    assert app.tick() is None

    app.delivers = True
    assert "first look" in app.tick(minutes=5)


def test_a_different_live_squad_asks_the_app_to_plan_again_once(views, tmp_path):
    app = App(views, tmp_path)
    for player in app._players():
        if player["player_id"] == 13:
            player.update(player_id=77, name="Someone else")

    assert app.tick() is None
    assert app.tick(minutes=5) is None
    assert app.calls.count(("POST", "/api/v1/workspace/refresh")) == 1
    assert app.sent == []


def test_nothing_is_sent_while_a_refresh_runs_or_the_plan_is_not_ready(views, tmp_path):
    app = App(views, tmp_path)
    app.refresh["status"] = "running"
    assert app.tick() is None
    assert ("POST", "/api/v1/integrations/fpl/sync") not in app.calls

    app.refresh.update(status="blocked", message="Official data is incomplete.")
    assert app.tick(hours=1) is None  # Days out: wait for the app to recover.
    app.now = DEADLINE - timedelta(hours=49)
    assert app.tick() is None  # Still more than two days out.
    alert = app.tick(hours=4)
    assert "needs attention" in alert and "Official data is incomplete." in alert
    assert app.tick(hours=4) is None  # Said once.


def test_chip_and_price_risk_raise_the_urgency(views, tmp_path):
    app = App(views, tmp_path)
    weekly = app.plan["decision"]["weekly"]
    weekly["chip_advice"].update(
        recommendation="bench_boost", recommended_action_id="chip-1", parent_action_id="move-1"
    )
    weekly["execution_timing"] = {
        "status": "ready", "recommendation": "wait", "headline": "Price risk",
        "detail": "The buy is close to a rise.", "affordability_at_risk": True,
        "next_price_change_at": "2026-12-22T01:30:00+00:00",
    }
    workspace = WorkspaceView.model_validate(app.plan)
    refresh = WorkspaceRefreshView.model_validate(app.refresh)

    plan = build_plan(workspace, refresh, active_chip=None, now=MIDDAY)
    assert plan.chip == "Play your Bench Boost"
    assert urgency(plan, MIDDAY) == TODAY
    assert "before tonight's price change (Tue 22 Dec, 01:30)" in render(plan, MIDDAY)

    played = build_plan(workspace, refresh, active_chip="bench_boost", now=MIDDAY)
    assert played.chip is None
    app.make_transfer()
    no_transfer = build_plan(
        WorkspaceView.model_validate(app.plan), refresh, active_chip="bench_boost", now=MIDDAY
    )
    assert urgency(no_transfer, MIDDAY) == EARLY
    assert urgency(no_transfer, DEADLINE - timedelta(hours=1)) == NOW


def test_plan_and_help_replies(views, tmp_path):
    app = App(views, tmp_path)

    full = app.notifier.answer("plan")
    assert "*Team*" in full and "Player 7" not in full and "Bruno Fernandes (C)" in full
    assert "62%" in app.notifier.answer("why")
    assert "Reply *done*" in app.notifier.answer("help")
    assert app.notifier.answer("anyone watching the match?") is None
    assert app.sent == []  # Replies go back through the plugin, not as new messages.


def test_a_daily_line_says_it_is_running_when_there_is_nothing_else_to_say(views, tmp_path):
    app = App(views, tmp_path, heartbeat=True)
    assert "first look" in app.tick()  # Day one: the plan itself is the sign of life.
    assert app.tick(hours=2) is None

    line = app.tick(hours=22)  # Next day, nothing new.
    assert line.startswith("FPL Agent is running.") and "captain Bruno Fernandes" in line
    assert "Still to do in FPL: 3 things" in line and "unchanged since yesterday" in line
    assert app.tick(hours=1) is None  # Once a day.

    assert "unchanged since yesterday" in app.tick(hours=24)
    app.connected = False  # FPL can no longer be read: the line says so.
    assert "haven't been able to read your FPL team" in app.tick(hours=24)


def test_the_daily_line_does_not_replace_the_day_before_reminder(views, tmp_path):
    app = App(views, tmp_path, heartbeat=True)
    app.tick()
    app.now = DEADLINE - timedelta(hours=20)
    reminder = app.tick()
    assert "DO THIS TODAY" in reminder and "For context" in reminder


def test_context_is_offered_without_asking_for_a_decision(views, tmp_path, monkeypatch):
    import numpy as np

    from fplagent_engine import score_shape
    from fplagent_web import notifier

    mass = np.zeros(len(score_shape.SCORES))
    mass[score_shape.SCORES == 2], mass[score_shape.SCORES == 6] = 0.4, 0.4
    mass[score_shape.SCORES == 12] = 0.2
    monkeypatch.setattr(score_shape, "production_score_shapes", lambda: {"MID": {}, "FWD": {}})
    monkeypatch.setattr(score_shape, "banded_pmf", lambda mean, shape: mass)
    workspace = views[0]
    captain = next(p for p in workspace.decision.recommended_squad.starters if p.captain)
    odds = notifier.captain_odds(captain)
    play = captain.play_probability
    assert f"{play * 0.4 + 1 - play:.0%}" in odds and f"{play * 0.2:.0%}" in odds
    assert "still the best pick" in odds

    class Row:
        def __init__(self, **values):
            self.__dict__.update(values)

    advice = Row(
        deadline_plan=[Row(chip="bench_boost", planned_event=6)],
        candidate_statuses=[Row(chip="bench_boost", gain_now=7.0)],
        next_opportunities=[Row(chip="bench_boost", event=5, projected_uplift=11.9),
                            Row(chip="bench_boost", event=6, projected_uplift=12.5)],
    )
    text = notifier.chip_weeks(advice, 4, "no_chip")
    assert text == (
        "Bench Boost by week: GW4 about 7.0, GW5 about 11.9, GW6 about 12.5. "
        "I'm playing it in GW6."
    )
    nothing = Row(deadline_plan=[], next_opportunities=[], candidate_statuses=[])
    assert notifier.chip_weeks(nothing, 4, "no_chip") is None


def test_league_update_goes_out_once_a_gameweek_and_on_request(views, tmp_path):
    app = App(views, tmp_path)
    app.plan["user"]["fpl_entry_id"] = 7
    tables = {"event": 16}
    asked = []

    def leagues(entry_id):
        asked.append(entry_id)
        return tables["event"], f"*Your leagues after GW{tables['event']}*"

    app.notifier.leagues = leagues
    assert "To do" in app.tick()  # the plan comes first
    assert app.tick(hours=2) == "*Your leagues after GW16*"
    assert app.tick(hours=2) is None  # not repeated
    tables["event"] = 17
    assert app.tick(hours=2) == "*Your leagues after GW17*"
    assert asked and set(asked) == {7}
    assert app.notifier.answer("Leagues") == "*Your leagues after GW17*"

    def broken(entry_id):
        raise RuntimeError("FPL is down")

    app.notifier.leagues = broken
    assert "FPL often goes offline" in app.notifier.answer("leagues")
    app.notifier.leagues = lambda entry_id: None
    assert app.notifier.answer("leagues") == "I have no league tables to show yet."
    app.notifier.leagues = broken
    assert app.tick(hours=2) is None  # a failed league read never stops the plan checks
