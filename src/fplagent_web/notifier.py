"""Tell the manager what to change in FPL, by WhatsApp, and stop when it is done.

The web app already keeps the weekly plan current: it re-checks official FPL
data on a cadence that tightens towards the deadline and re-plans on a material
change. This module is the part that reaches a phone. Every few minutes it

1. syncs the live FPL team, so it knows what has already been done,
2. works out what is still left to do against the published plan,
3. decides whether that is worth a message now, and
4. answers the replies "done", "skip", "plan" and "why".

It never changes anything in FPL. It reads the app's HTTP API and sends text.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fplagent_llm.paths import ROOT

from .decision_cli import CHIPS, close_calls, readiness
from .models import WorkspaceRefreshView, WorkspaceView

DEFAULT_STATE = ROOT / "data" / "web" / "state" / "notifier.json"
LONDON = ZoneInfo("Europe/London")
QUIET_FROM, QUIET_UNTIL = 22, 7  # no messages overnight unless the deadline is close
NOW, TODAY, EARLY = 3, 2, 1  # urgency levels
URGENCY_LABEL = {NOW: "DO THIS NOW", TODAY: "DO THIS TODAY", EARLY: "To do before the deadline (no rush yet)"}
# The least time between two unprompted messages at each urgency level.
MINIMUM_GAP = {NOW: timedelta(minutes=30), TODAY: timedelta(hours=2), EARLY: timedelta(hours=12)}
SYNC_GAP = {NOW: timedelta(minutes=10), TODAY: timedelta(minutes=20), EARLY: timedelta(hours=1)}
NOT_READY_ALERT_AFTER = timedelta(hours=3)
LEAGUE_CHECK_GAP = timedelta(hours=1)
HEARTBEAT_HOUR = 8  # the daily "still running" line goes out after this hour, UK time
STALE_SYNC = timedelta(hours=6)
HELP = (
    "Reply *done* when you've made the changes and I'll check them against FPL.\n"
    "*plan* shows the full team, *why* the reasoning, *skip* mutes this plan, "
    "*leagues* your mini-league places and chances."
)


@dataclass(frozen=True)
class Plan:
    """What the published decision asks for, and what the live team still lacks."""

    event: int
    deadline: datetime
    problems: tuple[str, ...] = ()
    transfers: tuple[str, ...] = ()  # still to make
    captaincy: str | None = None  # still to set
    chip: str | None = None  # still to play
    lineup: tuple[str, ...] = ()  # still to change
    headline: tuple[str, ...] = ()  # what the plan asks for, done or not
    full_team: tuple[str, ...] = ()
    coin_flips: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    chip_note: str | None = None
    why: str | None = None
    summary: tuple[str, ...] = ()  # the whole plan in a line or two, done or not
    captain_odds: str | None = None
    league_check: str | None = None
    chip_weeks: str | None = None
    price_risk: bool = False
    next_price_change: datetime | None = None
    squad_moved: bool = False  # the live 15 is neither the plan's start nor its end

    @property
    def todo(self) -> tuple[str, ...]:
        return (
            *self.transfers,
            *((self.chip,) if self.chip else ()),
            *((self.captaincy,) if self.captaincy else ()),
            *self.lineup,
        )

    @property
    def headline_key(self) -> str:
        return _digest([self.event, *self.headline])

    @property
    def todo_key(self) -> str:
        return _digest([self.event, *self.todo])


@dataclass
class State:
    event: int | None = None
    sent_headline: str | None = None
    sent_todo: str | None = None
    sent_at: str | None = None
    sent_level: int = 0
    skipped: str | None = None
    all_set_sent: bool = False
    claimed_done: bool = False
    synced_at: str | None = None
    refresh_asked_for: str | None = None
    not_ready_since: str | None = None
    not_ready_alerted: bool = False
    heartbeat_on: str | None = None  # UK date of the last daily line
    heartbeat_todo: str | None = None
    leagues_sent: int | None = None  # the Gameweek of the last league update sent
    extra: dict[str, Any] = field(default_factory=dict)


def _digest(parts: list[Any]) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]


def _when(value: datetime) -> str:
    local = value.astimezone(LONDON)
    return f"{local:%a} {local.day} {local:%b}, {local:%H:%M}"


def _left(delta: timedelta) -> str:
    minutes = max(0, int(delta.total_seconds() // 60))
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    if days:
        return f"{days}d {hours}h"
    return f"{hours}h {mins}m" if hours else f"{mins}m"


def captain_odds(captain: Any) -> str | None:
    """How often a captain with this forecast blanks or hauls, from past seasons.

    Uses the same forecast-banded score shapes as the simulator. A player who
    does not appear scores nothing, which counts as a blank.
    """
    if captain is None or len(getattr(captain, "fixtures", None) or []) != 1:
        return None
    try:
        from fplagent_engine.score_shape import SCORES, banded_pmf, production_score_shapes

        shapes = production_score_shapes()
        play = min(1.0, max(0.05, float(captain.play_probability)))
        mass = banded_pmf(float(captain.expected_points) / play, shapes[captain.position])
        if mass is None:
            return None
        blank = play * float(mass[SCORES <= 2].sum()) + (1 - play)
        haul = play * float(mass[SCORES >= 10].sum())
    except Exception:  # noqa: BLE001 - context only; never block the message
        return None
    return (
        f"Captain {captain.name}: players with this forecast score 2 or fewer about "
        f"{blank:.0%} of the time and 10 or more about {haul:.0%}. He is still the best pick."
    )


def chip_weeks(advice: Any, event: int, recommended: str) -> str | None:
    """Bench Boost worth week by week, when it is the chip in play.

    This week's figure is the planner's own, which allows for the points the
    bench would have added through automatic substitutions anyway.
    """
    planned = next((row for row in advice.deadline_plan if row.chip == "bench_boost"), None)
    if planned is None and recommended != "bench_boost":
        return None
    now = next(
        (row.gain_now for row in advice.candidate_statuses if row.chip == "bench_boost"), None
    )
    weeks = {} if now is None else {event: now}
    for row in advice.next_opportunities:
        if row.chip == "bench_boost" and row.projected_uplift is not None:
            weeks[row.event] = row.projected_uplift
    if len(weeks) < 2:
        return None
    chosen = event if recommended == "bench_boost" else planned.planned_event if planned else None
    return (
        "Bench Boost by week: "
        + ", ".join(f"GW{week} about {value:.1f}" for week, value in sorted(weeks.items()))
        + (f". I'm playing it in GW{chosen}." if chosen else ".")
    )


def build_plan(
    workspace: WorkspaceView,
    refresh: WorkspaceRefreshView,
    *,
    active_chip: str | None,
    now: datetime,
) -> Plan:
    """Compare the published decision with the team as it stands in FPL."""
    event = workspace.phase.decision_event or workspace.phase.event
    deadline = datetime.fromisoformat(
        workspace.phase.decision_deadline or workspace.phase.deadline
    ).astimezone(UTC)
    problems = tuple(readiness(workspace, refresh, now=now))
    weekly = workspace.decision.weekly
    selected = weekly.selected
    if problems or selected is None or weekly.chip_advice is None:
        return Plan(event=event, deadline=deadline, problems=problems or ("No plan yet.",))

    target = workspace.decision.recommended_squad
    live = workspace.squad
    live_ids = {p.player_id for p in [*live.starters, *live.bench]}
    target_ids = {p.player_id for p in [*target.starters, *target.bench]}
    before_ids = (
        target_ids - {t.incoming_player_id for t in selected.transfers}
    ) | {t.outgoing_player_id for t in selected.transfers}
    name = {p.player_id: p.name for p in [*target.starters, *target.bench]}

    transfers = tuple(
        f"Transfer: sell {t.outgoing_name}, buy {t.incoming_name} (£{t.incoming_price:.1f}m)"
        for t in selected.transfers
        if t.incoming_player_id not in live_ids
    )
    hit = selected.incremental_points_cost
    if transfers and hit:
        transfers = (*transfers, f"That costs a {hit}-point hit, which the plan allows for.")

    live_captain = next((p.player_id for p in live.starters if p.captain), None)
    live_vice = next((p.player_id for p in live.starters if p.vice_captain), None)
    captaincy = None
    if (live_captain, live_vice) != (selected.captain_player_id, selected.vice_captain_player_id):
        captaincy = f"Captain {selected.captain_name}, vice-captain {selected.vice_captain_name}"

    recommended_chip = weekly.chip_advice.recommendation
    chip = None
    if recommended_chip != "no_chip" and active_chip != recommended_chip:
        chip = f"Play your {CHIPS.get(recommended_chip, recommended_chip)}"

    lineup: list[str] = []
    live_starters = {p.player_id for p in live.starters}
    target_starters = {p.player_id for p in target.starters}
    coming_in = [name[i] for i in selected.starter_player_ids if i not in live_starters]
    going_out = [p.name for p in target.bench if p.player_id in live_starters]
    if coming_in or going_out:
        lineup.append(
            "Start " + ", ".join(coming_in or ["the XI below"])
            + (" and bench " + ", ".join(going_out) if going_out else "")
        )
    target_bench = [p for p in target.bench if p.position != "GK"]
    live_bench = [p.player_id for p in live.bench if p.position != "GK"]
    if live_starters == target_starters and live_bench != [p.player_id for p in target_bench] or coming_in or going_out:
        lineup.append("Bench order: " + ", ".join(p.name for p in target_bench))

    by_position: dict[str, list[str]] = {}
    for player in target.starters:
        mark = " (C)" if player.captain else " (V)" if player.vice_captain else ""
        by_position.setdefault(player.position, []).append(player.name + mark)
    full_team = (
        *(f"{position}: {', '.join(by_position[position])}"
          for position in ("GK", "DEF", "MID", "FWD") if position in by_position),
        "Bench: " + ", ".join(p.name for p in target_bench)
        + "".join(f" | reserve keeper {p.name}" for p in target.bench if p.position == "GK"),
    )
    headline = (
        *(f"{t.outgoing_player_id}>{t.incoming_player_id}" for t in selected.transfers),
        f"captain {selected.captain_player_id}",
        f"chip {recommended_chip}",
    )
    flags = tuple(
        f"{p.name}: {p.news}"
        for p in [*target.starters, *target.bench]
        if p.availability_status != "a" and p.news
    )
    chip_note = None
    planned = [row for row in weekly.chip_advice.deadline_plan if not row.play_now]
    if recommended_chip == "no_chip" and planned:
        chip_note = "No chip this week. " + "; ".join(
            f"{CHIPS.get(row.chip, row.chip)} is pencilled in for GW{row.planned_event}"
            + (f" (about {row.expected_gain:.0f} points)" if row.expected_gain is not None else "")
            for row in planned
        ) + "."
    why = None
    if weekly.expected_gain_vs_roll is not None and selected.transfers:
        why = (
            f"The move is worth about {weekly.expected_gain_vs_roll:+.1f} points over the next "
            "five Gameweeks against keeping the transfer"
            + (f", and comes out ahead in {weekly.beat_roll_probability:.0%} of simulations."
               if weekly.beat_roll_probability is not None else ".")
        )
    captain = next((p for p in target.starters if p.captain), None)
    summary = (
        *(f"sell {t.outgoing_name}, buy {t.incoming_name}" for t in selected.transfers),
        *(() if selected.transfers else ("no transfer",)),
        f"captain {selected.captain_name}, vice {selected.vice_captain_name}",
        "no chip" if recommended_chip == "no_chip"
        else f"play {CHIPS.get(recommended_chip, recommended_chip)}",
    )
    timing = weekly.execution_timing
    next_change = (
        datetime.fromisoformat(timing.next_price_change_at).astimezone(UTC)
        if timing and timing.next_price_change_at else None
    )
    return Plan(
        event=event,
        deadline=deadline,
        transfers=transfers,
        captaincy=captaincy,
        chip=chip,
        lineup=tuple(lineup),
        headline=headline,
        full_team=full_team,
        coin_flips=tuple(close_calls(target.starters, target.bench)),
        flags=flags,
        chip_note=chip_note,
        why=why,
        summary=summary,
        captain_odds=captain_odds(captain),
        league_check=weekly.league_check,
        chip_weeks=chip_weeks(weekly.chip_advice, event, recommended_chip),
        price_risk=bool(timing and timing.affordability_at_risk),
        next_price_change=next_change,
        squad_moved=live_ids not in (target_ids, before_ids),
    )


def urgency(plan: Plan, now: datetime) -> int:
    left = plan.deadline - now
    if left <= timedelta(hours=3):
        return NOW
    if left <= timedelta(hours=24):
        return TODAY
    # A price move that would make the planned transfer unaffordable cannot wait.
    if plan.price_risk and plan.transfers:
        return TODAY
    return EARLY


def render(plan: Plan, now: datetime, *, full: bool = False, opening: str | None = None) -> str:
    level = urgency(plan, now)
    lines = [
        f"*FPL Agent | GW{plan.event}*" + (f" | {opening}" if opening else ""),
        f"Deadline {_when(plan.deadline)} ({_left(plan.deadline - now)} left)",
        "",
    ]
    if plan.todo:
        lines.append(f"*{URGENCY_LABEL[level]}*")
        lines += [f"{index}. {item}" for index, item in enumerate(plan.todo, 1)]
        if level == EARLY:
            lines.append(
                "Team news can still change this. I'll message again if it does, "
                "and the day before the deadline."
            )
        elif plan.price_risk and plan.transfers and plan.deadline - now > timedelta(hours=24):
            lines.append(
                "Make the transfer before tonight's price change"
                + (f" ({_when(plan.next_price_change)})" if plan.next_price_change else "")
                + ": after it the move may no longer be affordable."
            )
    else:
        lines.append("*Nothing to do.* Your FPL team matches the plan.")
    if plan.chip_note:
        lines += ["", plan.chip_note]
    if plan.flags:
        lines += ["", "*Injury and suspension flags*", *plan.flags]
    if full or level >= TODAY:
        lines += ["", "*Team*", *plan.full_team]
    context = [
        *((plan.captain_odds,) if plan.captain_odds else ()),
        *((plan.chip_weeks,) if plan.chip_weeks else ()),
        *((plan.league_check,) if plan.league_check else ()),
        *(f"Coin flip: {flip}" for flip in plan.coin_flips),
    ]
    if context and (full or level >= TODAY):
        lines += [
            "",
            "*For context* (nothing for you to decide, the plan above already weighs it)",
            *context,
        ]
    if full and plan.why:
        lines += ["", plan.why]
    lines += ["", "Reply *done* when it's made, *plan* for the full team, *skip* to mute this."]
    return "\n".join(lines)


class Notifier:
    """One tick decides whether to message; ``answer`` handles a reply."""

    def __init__(
        self,
        *,
        api: Callable[[str, str], dict[str, Any]],
        send: Callable[[str], bool],
        active_chip: Callable[[WorkspaceView], str | None],
        state_path: Path = DEFAULT_STATE,
        clock: Callable[[], datetime] | None = None,
        heartbeat: bool = True,
        leagues: Callable[[int], tuple[int, str] | None] | None = None,
    ) -> None:
        self.heartbeat = heartbeat
        # Given the FPL entry id, returns (Gameweek, message) once that Gameweek's
        # league tables are final.
        self.leagues = leagues
        self._entry_id: int | None = None
        self._leagues_checked: datetime | None = None
        self._leagues_failed = False
        self.api = api
        self.send = send
        self.active_chip = active_chip
        self.state_path = state_path
        self.clock = clock or (lambda: datetime.now(tz=UTC))
        self._lock = threading.RLock()

    # -- state -----------------------------------------------------------------
    def _load(self) -> State:
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
            known = {k: v for k, v in raw.items() if k in State.__dataclass_fields__}
            return State(**known)
        except (OSError, ValueError, TypeError):
            return State()

    def _save(self, state: State) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state.__dict__, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.state_path)

    # -- reading the app -------------------------------------------------------
    def _sync(self) -> bool:
        """Read the live team from FPL. False when FPL could not be reached."""
        try:
            if self.api("GET", "/api/v1/integrations/fpl").get("status") != "connected":
                return False
            result = self.api("POST", "/api/v1/integrations/fpl/sync")
        except Exception:  # noqa: BLE001 - a failed sync is retried on the next tick
            return False
        return result.get("status") == "synced" and result.get("manager_state_status") == "ready"

    def _plan(self, now: datetime) -> tuple[Plan, WorkspaceRefreshView]:
        refresh = WorkspaceRefreshView.model_validate(
            self.api("GET", "/api/v1/workspace/refresh")
        )
        workspace = WorkspaceView.model_validate(self.api("GET", "/api/v1/workspace"))
        self._entry_id = workspace.user.fpl_entry_id
        plan = build_plan(
            workspace, refresh, active_chip=self.active_chip(workspace), now=now
        )
        return plan, refresh

    # -- the periodic check ----------------------------------------------------
    def tick(self) -> str | None:
        """Sync, compare, and send at most one message. Returns what was sent."""
        with self._lock:
            now = self.clock()
            state = self._load()
            plan, refresh = self._plan(now)
            level = urgency(plan, now) if not plan.problems else EARLY
            last_sync = datetime.fromisoformat(state.synced_at) if state.synced_at else None
            due = last_sync is None or now - last_sync >= SYNC_GAP[level] or state.claimed_done
            if refresh.status != "running" and due and self._sync():
                state.synced_at = now.isoformat()
                plan, refresh = self._plan(now)
            if state.event != plan.event:
                state = State(
                    event=plan.event, synced_at=state.synced_at,
                    heartbeat_on=state.heartbeat_on, leagues_sent=state.leagues_sent,
                )
            message = self._decide(plan, refresh, state, now)
            if message is None:
                message = self._league_update(state, now)
            if message is None and self.heartbeat:
                message = self._heartbeat(plan, refresh, state, now)
            if message is not None and not self.send(message):
                message = None  # Not delivered: leave the state so the next tick retries.
            else:
                self._save(state)
            return message

    def _decide(
        self, plan: Plan, refresh: WorkspaceRefreshView, state: State, now: datetime
    ) -> str | None:
        if refresh.status == "running":
            return None
        if plan.problems:
            return self._not_ready(plan, state, now)
        state.not_ready_since, state.not_ready_alerted = None, False

        # The live 15 no longer matches where the plan starts or ends (a different
        # transfer was made, or a price moved): have the app plan again from it.
        if plan.squad_moved:
            if state.refresh_asked_for != plan.todo_key:
                state.refresh_asked_for = plan.todo_key
                try:
                    self.api("POST", "/api/v1/workspace/refresh")
                except Exception:  # noqa: BLE001 - retried on the next tick
                    state.refresh_asked_for = None
            return None

        level = urgency(plan, now)
        if not plan.todo:
            if state.all_set_sent or not (state.sent_todo or state.claimed_done):
                state.claimed_done = False
                return None  # Never told to do anything, or already confirmed.
            state.all_set_sent, state.claimed_done = True, False
            state.sent_todo, state.sent_headline = plan.todo_key, plan.headline_key
            return self._all_set(plan, now)

        if state.claimed_done:
            state.claimed_done = False
            return self._remember(
                plan, state, now, render(plan, now, opening="not quite done"), level
            )
        if state.skipped == plan.headline_key:
            return None
        local_hour = now.astimezone(LONDON).hour
        if level < NOW and (local_hour >= QUIET_FROM or local_hour < QUIET_UNTIL):
            return None

        last = datetime.fromisoformat(state.sent_at) if state.sent_at else None
        waited = last is None or now - last >= MINIMUM_GAP[level]
        # Far from the deadline only a change to the transfers, captain or chip is
        # worth a message: line-up coin flips can swap back and forth all week.
        changed = (
            state.sent_headline != plan.headline_key
            if level == EARLY
            else state.sent_todo != plan.todo_key
        )
        escalated = level > state.sent_level
        if escalated or (changed and waited):
            opening = (
                "first look" if state.sent_todo is None
                else "reminder" if not changed
                else "plan changed"
            )
            state.all_set_sent = False
            return self._remember(plan, state, now, render(plan, now, opening=opening), level)
        return None

    def _league_message(self) -> tuple[int, str] | None:
        self._leagues_failed = False
        if self.leagues is None or self._entry_id is None:
            return None
        try:
            return self.leagues(self._entry_id)
        except Exception:  # noqa: BLE001 - league odds are extra; they never block a plan
            self._leagues_failed = True
            return None

    def _league_update(self, state: State, now: datetime) -> str | None:
        """Once a Gameweek, when its scores are final: places and chances in each league."""
        if not HEARTBEAT_HOUR <= now.astimezone(LONDON).hour < QUIET_FROM:
            return None
        if self._leagues_checked is not None and now - self._leagues_checked < LEAGUE_CHECK_GAP:
            return None
        self._leagues_checked = now
        result = self._league_message()
        if result is None or (state.leagues_sent is not None and result[0] <= state.leagues_sent):
            return None
        state.leagues_sent = result[0]
        return result[1]

    def _heartbeat(
        self, plan: Plan, refresh: WorkspaceRefreshView, state: State, now: datetime
    ) -> str | None:
        """One short line a day, so silence never looks the same as "no change"."""
        local = now.astimezone(LONDON)
        today = local.date().isoformat()
        if state.heartbeat_on == today or not HEARTBEAT_HOUR <= local.hour < QUIET_FROM:
            return None
        if refresh.status == "running":
            return None  # Wait for the plan being worked out.
        sent = datetime.fromisoformat(state.sent_at) if state.sent_at else None
        if sent is not None and sent.astimezone(LONDON).date().isoformat() == today:
            state.heartbeat_on, state.heartbeat_todo = today, plan.todo_key
            return None  # Already heard from me today.
        left = _left(plan.deadline - now)
        if plan.problems and plan.deadline <= now:
            body = "No new plan yet. The next one follows once this Gameweek's matches are in."
        elif plan.problems:
            body = (
                f"I have no usable GW{plan.event} plan right now ({plan.problems[0]}) "
                f"{left} to the deadline."
            )
        else:
            change = (
                "" if state.heartbeat_todo is None
                else " unchanged since yesterday" if state.heartbeat_todo == plan.todo_key
                else " updated since yesterday"
            )
            body = f"GW{plan.event} plan{change}: {'; '.join(plan.summary)}. "
            body += (
                f"Still to do in FPL: {len(plan.todo)} thing{'s' if len(plan.todo) != 1 else ''}. "
                if plan.todo else "Your FPL team already matches it. "
            )
            body += f"{left} to the deadline."
        synced = datetime.fromisoformat(state.synced_at) if state.synced_at else None
        if synced is None or now - synced > STALE_SYNC:
            body += (
                " I haven't been able to read your FPL team"
                + (f" since {_when(synced)}" if synced else "")
                + ", so I can't see changes you make."
            )
        state.heartbeat_on, state.heartbeat_todo = today, plan.todo_key
        return f"FPL Agent is running. {body}"

    def _remember(
        self, plan: Plan, state: State, now: datetime, message: str, level: int
    ) -> str:
        state.sent_headline, state.sent_todo = plan.headline_key, plan.todo_key
        state.sent_at, state.sent_level = now.isoformat(), level
        return message

    def _all_set(self, plan: Plan, now: datetime) -> str:
        lines = [
            f"*FPL Agent | GW{plan.event}* | all set",
            "Your FPL team matches the plan. I checked it against FPL just now.",
            *plan.full_team,
        ]
        if plan.chip_note:
            lines.append(plan.chip_note)
        lines.append(
            f"Deadline {_when(plan.deadline)}. I'll only message again if the plan changes."
        )
        return "\n".join(lines)

    def _not_ready(self, plan: Plan, state: State, now: datetime) -> str | None:
        if plan.deadline <= now:
            return None  # Between Gameweeks: the next plan is not due yet.
        since = (
            datetime.fromisoformat(state.not_ready_since) if state.not_ready_since else now
        )
        state.not_ready_since = since.isoformat()
        soon = plan.deadline - now <= timedelta(hours=48)
        if state.not_ready_alerted or not soon or now - since < NOT_READY_ALERT_AFTER:
            return None
        state.not_ready_alerted = True
        return (
            f"*FPL Agent | GW{plan.event}* | needs attention\n"
            f"I haven't had a usable plan for {_left(now - since)} and the deadline is "
            f"{_when(plan.deadline)}.\n{plan.problems[0]}"
        )

    # -- replies ---------------------------------------------------------------
    def answer(self, text: str) -> str | None:
        """Reply to a message from the group. None means stay silent."""
        word = "".join(ch for ch in text.lower().strip() if ch.isalpha() or ch == " ").strip()
        with self._lock:
            now = self.clock()
            state = self._load()
            if word in {"done", "all done", "done it", "made", "sorted"}:
                synced = self._sync()
                if synced:
                    state.synced_at = now.isoformat()
                plan, refresh = self._plan(now)
                if not synced or refresh.status == "running" or plan.problems or plan.squad_moved:
                    state.claimed_done = True
                    self._save(state)
                    return (
                        "Thanks. I can't confirm it against FPL this minute, so I'll check "
                        "shortly and tell you if anything is left."
                    )
                if state.event != plan.event:
                    state = State(event=plan.event, synced_at=state.synced_at)
                if plan.todo:
                    reply = render(plan, now, opening="not quite done")
                    self._remember(plan, state, now, reply, urgency(plan, now))
                else:
                    state.all_set_sent, state.claimed_done = True, False
                    state.sent_todo, state.sent_headline = plan.todo_key, plan.headline_key
                    reply = self._all_set(plan, now)
                self._save(state)
                return reply
            if word in {"skip", "ignore", "mute", "leave it"}:
                plan, _ = self._plan(now)
                state.skipped, state.claimed_done = plan.headline_key, False
                self._save(state)
                return (
                    f"Muted for GW{plan.event}. I'll message again only if the transfers, "
                    "captain or chip change."
                )
            if word in {"plan", "team", "status", "why", "update"}:
                plan, refresh = self._plan(now)
                if refresh.status == "running":
                    return "A new plan is being worked out. Ask again in about ten minutes."
                if plan.problems:
                    return f"No usable plan right now. {plan.problems[0]}"
                return render(plan, now, full=True)
            if word in {"leagues", "league", "table", "tables"}:
                if self._entry_id is None:
                    self._plan(now)
                result = self._league_message()
                if result:
                    return result[1]
                if self._leagues_failed:
                    return (
                        "I can't read the league tables right now. FPL often goes offline for "
                        "an hour or so after a deadline. Try again later."
                    )
                return "I have no league tables to show yet."
            if word in {"help", "hi", "hello"}:
                return HELP
            return None
