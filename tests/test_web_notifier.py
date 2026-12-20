from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fplagent_web.models import WorkspaceRefreshView, WorkspaceView
from fplagent_web.notifier import EARLY, NOW, TODAY, Notifier, build_plan, render, urgency

DEADLINE = datetime(2026, 12, 26, 11, tzinfo=UTC)
MIDDAY = datetime(2026, 12, 21, 12, tzinfo=UTC)


class App:
    """Stands in for the web app: a plan, a live FPL team and a clock."""

    def __init__(self, views, tmp_path):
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
