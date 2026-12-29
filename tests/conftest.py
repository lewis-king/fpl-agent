"""Fixtures shared between test modules."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from fplagent_web.models import DeadlineScheduleView, WorkspaceRefreshView, WorkspaceView

STAMP = "2026-09-11T10:00:00+00:00"


@pytest.fixture
def views():
    """A ready weekly plan whose live FPL team already matches it."""
    starters = [1, 2, 3, 4, 7, 8, 9, 10, 12, 13, 14]
    bench = [15, 5, 6, 11]  # reserve GK first in API order, not outfield priority #1
    players = {}
    for player_id in range(1, 16):
        position = (
            "GK"
            if player_id in {1, 15}
            else "DEF"
            if player_id <= 6
            else "MID"
            if player_id <= 11
            else "FWD"
        )
        fixture = {
            "opponent": "ARS",
            "venue": "H",
            "difficulty": 3,
            "kickoff_time": "2099-09-13T15:00:00Z",
            "label": "ARS (H)",
        }
        players[player_id] = {
            "player_id": player_id,
            "name": "Bruno Fernandes" if player_id == 7 else f"Player {player_id}",
            "position": position,
            "team": "Test club",
            "team_short_name": "TST",
            "price": 6.0,
            "expected_points": 4.25,
            "robust_points": 4.0,
            "expected_minutes": 80,
            "play_probability": 0.95,
            "fixture": fixture,
            "fixtures": [fixture],
            "role": "starter" if player_id in starters else "bench",
            "order": (starters if player_id in starters else bench).index(player_id) + 1,
            "captain": player_id == 7,
            "vice_captain": player_id == 8,
            "availability_status": "a",
            "news": "",
            "participation": {
                "evidence_status": "clear",
                "confidence": "high",
                "headline": "Clear",
                "detail": "No flags",
                "states": {
                    "dnp": 0.05,
                    "minutes_1_59": 0.05,
                    "minutes_60_89": 0.8,
                    "minutes_90_plus": 0.1,
                },
            },
        }
    selected = {
        "action_id": "move-1",
        "route_type": "one_free_transfer",
        "label": "Improve the forward slot",
        "transfer_count": 1,
        "transfers": [
            {
                "outgoing_player_id": 99,
                "outgoing_name": "Old forward",
                "incoming_player_id": 12,
                "incoming_name": "Player 12",
                "incoming_price": 6,
            }
        ],
        "formation": "3-4-3",
        "captain_player_id": 7,
        "captain_name": "Bruno Fernandes",
        "vice_captain_player_id": 8,
        "vice_captain_name": "Player 8",
        "starter_player_ids": starters,
        "bench_player_ids": bench,
        "projected_points": 53.87,
        "incremental_points_cost": 0,
        "next_free_transfers": 1,
        "terminal_free_transfers": 2,
        "terminal_transfer_value": 1.2,
        "event_lineups": [
            {
                "event": event,
                "formation": "3-4-3",
                "projected_points": 53.87,
                "starter_player_ids": starters,
                "bench_player_ids": bench,
                "captain_player_id": 7,
                "vice_captain_player_id": 8,
            }
            for event in range(4, 9)
        ],
    }
    recommended = {
        "event": 4,
        "source": "weekly_decision",
        "action_id": "move-1",
        "formation": "3-4-3",
        "expected_points": 53.87,
        "starters": [players[p] for p in starters],
        "bench": [players[p] for p in bench],
    }
    current = {k: v for k, v in recommended.items() if k not in {"event", "action_id", "source"}}
    current.update(
        source="connected",
        confirmed=True,
        requires_confirmation=False,
        budget_spent=98.5,
        bank=1.5,
        candidate_id="current-15",
        source_label="Synced FPL",
    )
    captain = {
        "captain_player_id": 7,
        "captain_name": "Bruno Fernandes",
        "vice_captain_player_id": 8,
        "vice_captain_name": "Player 8",
        "current_captain_player_id": 7,
        "current_captain_name": "Bruno Fernandes",
        "current_vice_captain_player_id": 8,
        "current_vice_captain_name": "Player 8",
        "recommendation_aligned": True,
        "lineup_recommendation_aligned": True,
        "recommended_formation": "3-4-3",
        "evidence_status": "ready",
        "score_metric": "robust",
        "score_edge": 1,
        "receipt_id": "captain-1",
        "main_risk": "Variance",
    }
    workspace = WorkspaceView.model_validate(
        {
            "generated_at": STAMP,
            "user": {
                "user_id": "local",
                "display_name": "Test",
                "manager_id": 1,
                "connection_state": "connected",
            },
            "phase": {
                "phase": "pre_deadline",
                "season": "2026-27",
                "event": 4,
                "label": "GW4",
                "title": "Decision",
                "narrative": "Choose",
                "deadline": "2099-09-12T12:30:00Z",
                "deadline_label": "Upcoming",
                "decision_event": 4,
                "primary_action": "manage_team",
                "decision_modules": ["transfers", "chips"],
            },
            "freshness": {
                "status": "fresh",
                "observed_at": STAMP,
                "model_generated_at": STAMP,
                "squad_synced_at": STAMP,
                "age_seconds": 0,
                "refresh_required": False,
                "message": "Fresh",
            },
            "participation": {"status": "current", "headline": "Clear", "detail": "Checked"},
            "squad": current,
            "critique": {
                "status": "strong",
                "headline": "Good",
                "summary": "Sound",
                "benchmark_expected_points": 50,
                "expected_points_delta": 3.87,
                "strengths": [],
                "concerns": [],
                "suggested_questions": [],
            },
            "decision": {
                "status": "confirmed",
                "captain": captain,
                "recommended_squad": recommended,
                "comparison": {
                    "status": "adopt_recommendation",
                    "authoritative_squad": "weekly",
                    "incumbent_candidate_id": "current-15",
                    "current_expected_points": 50,
                    "headline": "Make a move",
                    "detail": "Passed",
                },
                "horizon": [],
                "evidence": [],
                "recommendation": "Move",
                "caveat": "Uncertain",
                "weekly": {
                    "status": "ready",
                    "event": 4,
                    "created_at": STAMP,
                    "selected": selected,
                    "promotion_status": "promoted",
                    "explanation": "Passed paired gates.",
                    "expected_gain_vs_roll": 2.19,
                    "worst_scenario_gain": 0.94,
                    "confidence_scenario": "residual",
                    "confidence_low": 1.0,
                    "confidence_high": 3.0,
                    "beat_roll_probability": 0.62,
                    "receipt_path": "data/decisions/test.json",
                    "receipt_sha256": "abc123",
                    "chip_advice": {
                        "recommendation": "no_chip",
                        "headline": "Save chips",
                        "detail": "Better future opportunities",
                        "half_expiry_event": 19,
                        "candidate_statuses": [{"chip": "wildcard", "status": "research_only"}],
                        "next_opportunities": [
                            {"event": 7, "chip": "bench_boost", "projected_uplift": 13.24}
                        ],
                    },
                },
            },
            "capabilities": {},
        }
    )
    refresh = WorkspaceRefreshView(
        status="published",
        event=4,
        run_id="run-1",
        receipt_path="data/manifests/fpl-weekly-deadline-pipeline.json",
        receipt_sha256="pipeline-manifest-hash",
        completed_at=STAMP,
        published=True,
        message="Published",
    )
    schedule = DeadlineScheduleView(
        status="covered",
        checked_at=STAMP,
        event=4,
        last_validated_at=STAMP,
        message="Covered",
        cadence_label="2-hour cadence",
    )
    return workspace, refresh, schedule


# --- Frozen FPL data -------------------------------------------------------
#
# `data/` is git-ignored and changes every Gameweek, so a test that reads it
# passes or fails with the calendar. These fixtures serve a small point-in-time
# copy instead: the official FPL snapshot observed at 2026-08-19 15:28 UTC, which
# is the one the published 2026-27 GW1 forecast was built from (public catalogue
# data only), plus the published GW1 decision with the GW1 forecast rows of its
# fifteen players.

FIXTURES = Path(__file__).parent / "fixtures"
GW1_SNAPSHOT = FIXTURES / "fpl_gw1_snapshot"
GW1_PUBLISHED = FIXTURES / "web_gw1"
GW1_NOW = datetime(2026, 8, 21, 17, tzinfo=UTC)  # after the decision, before the deadline

_SNAPSHOT_TABLES = {
    "players": {
        "known_name": "VARCHAR",
        "status": "VARCHAR",
        "selected_by_percent": "VARCHAR",
    },
    "teams": {},
    "positions": {},
    "events": {"deadline_time": "VARCHAR"},
    "fixtures": {"kickoff_time": "VARCHAR"},
}


def build_gw1_database(path: Path) -> Path:
    """Write the frozen snapshot as the `fpl_current_*` tables the app reads."""
    meta = json.loads((GW1_SNAPSHOT / "snapshot.json").read_text(encoding="utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(path))
    try:
        for table, types in _SNAPSHOT_TABLES.items():
            overrides = ", ".join(f"'{column}': '{kind}'" for column, kind in types.items())
            options = f", types = {{{overrides}}}" if overrides else ""
            connection.execute(
                f"""
                CREATE TABLE fpl_current_{table} AS
                SELECT ? AS season, ? AS snapshot_at, *
                FROM read_csv(?, header = true{options})
                """,
                [meta["season"], meta["snapshot_at"], str(GW1_SNAPSHOT / f"{table}.csv")],
            )
        rules = meta["rules"]
        columns = ", ".join(rules)
        connection.execute(
            f"""
            CREATE TABLE fpl_current_rules AS
            SELECT ? AS season, ? AS snapshot_at, {columns}
            FROM (SELECT {", ".join(f"CAST(? AS BIGINT) AS {name}" for name in rules)})
            """,
            [meta["season"], meta["snapshot_at"], *rules.values()],
        )
    finally:
        connection.close()
    return path


@pytest.fixture(scope="session")
def gw1_database(tmp_path_factory) -> Path:
    """A DuckDB holding the frozen pre-GW1 catalogue, calendar, fixtures and rules."""
    return build_gw1_database(tmp_path_factory.mktemp("gw1-snapshot") / "fpl_history.duckdb")


@pytest.fixture(scope="session")
def gw1_catalog(gw1_database):
    """The player catalogue as it stood before the GW1 deadline."""
    from fplagent_llm.screenshot_import import load_current_catalog

    return load_current_catalog(gw1_database)


@pytest.fixture
def gw1_workspace(gw1_database, tmp_path, monkeypatch) -> SimpleNamespace:
    """Point the web workspace at the frozen GW1 files and stop its clock before the deadline.

    Explicit arguments in a test still win. Nothing under `data/` is read: the
    weekly receipts and manifests default to absent, as they were in preseason.
    """
    from fplagent_web import preseason
    from fplagent_web.preseason import PreseasonSquadService
    from fplagent_web.workspace import WorkspaceBuilder

    files = SimpleNamespace(
        decision=GW1_PUBLISHED / "decision.json",
        forecasts=GW1_PUBLISHED / "forecasts.parquet",
        components=GW1_PUBLISHED / "components.parquet",
        database=gw1_database,
        now=GW1_NOW,
    )
    absent = tmp_path / "absent"
    builder_init = WorkspaceBuilder.__init__
    builder_build = WorkspaceBuilder.build
    service_init = PreseasonSquadService.__init__

    def init_builder(builder, **kwargs):
        kwargs.setdefault("decision_path", files.decision)
        kwargs.setdefault("forecast_path", files.forecasts)
        kwargs.setdefault("component_path", files.components)
        kwargs.setdefault("database_path", files.database)
        kwargs.setdefault("active_decision_path", absent / "active-decision.json")
        kwargs.setdefault("profile_path", absent / "profile.json")
        kwargs.setdefault("deadline_status_path", None)
        kwargs.setdefault("weekly_decision_path", None)
        kwargs.setdefault("availability_watch_path", None)
        kwargs.setdefault("deadline_pack_path", None)
        kwargs.setdefault("deadline_pipeline_path", absent / "pipeline-receipt.json")
        builder_init(builder, **kwargs)

    def build(builder, *, now=None):
        return builder_build(builder, now=now or files.now)

    def init_service(service, **kwargs):
        kwargs.setdefault("published_decision_path", files.decision)
        kwargs.setdefault("active_decision_path", absent / "active-decision.json")
        kwargs.setdefault("database_path", files.database)
        kwargs.setdefault("forecast_path", files.forecasts)
        service_init(service, **kwargs)

    monkeypatch.setattr(WorkspaceBuilder, "__init__", init_builder)
    monkeypatch.setattr(WorkspaceBuilder, "build", build)
    monkeypatch.setattr(PreseasonSquadService, "__init__", init_service)
    # A squad adopted during the test is stamped with the same frozen time.
    monkeypatch.setattr(preseason, "_utc_now", lambda: files.now.isoformat())
    return files
