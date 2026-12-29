from __future__ import annotations

import hashlib
import json
import shutil
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fplagent_llm import conversation_corpus
from fplagent_llm.conversation_corpus import (
    FAMILY_TARGETS,
    _split_for_group,
    _squad_for,
    _tool_scenario,
    build_conversation_corpus,
    load_corpus_context,
)
from fplagent_llm.paths import ROOT
from fplagent_llm.tool_contracts import validate_tool_arguments

FROZEN_FORECASTS = Path(__file__).parent / "fixtures" / "fpl_gw1_snapshot" / "forecasts.parquet"
SCREENSHOT_ROWS = {"train": 960, "validation": 120, "test": 120}


def _screenshot_row(split: str, index: int) -> dict:
    name = f"frozen-squad-{split}-{index:04d}"
    return {
        "id": f"{name}-mobile-pitch-canvas",
        "messages": [
            {"role": "system", "content": "You are FPLAgent."},
            {
                "role": "user",
                "content": [
                    {"type": "image", "path": f"images/{name}.png"},
                    {"type": "text", "text": "Extract this FPL team screenshot into JSON only."},
                ],
            },
            {"role": "assistant", "content": json.dumps({"players": [], "unresolved": []})},
        ],
        "metadata": {"split": split, "squad_id": name, "synthetic": True},
    }


@pytest.fixture
def corpus_database(tmp_path: Path, gw1_database: Path, monkeypatch) -> Path:
    """A stand-in project root holding every input the corpus builder reads.

    The builder takes its inputs from `data/`, which is git-ignored and moves with
    the season. Here it gets the frozen pre-GW1 snapshot and that week's published
    forecast (rounded to two places), the community intent categories as counts
    only, and screenshot rows of the right shape and number with placeholder images.
    """
    root = tmp_path / "root"
    database = root / "data" / "fpl_history.duckdb"
    forecasts = root / "data" / "model" / "forecasts" / "2026-27-preseason.parquet"
    intents = root / "data" / "processed" / "veterans" / "rows.parquet"
    screenshots = root / "data" / "llm" / "generated" / "screenshot_corpus_v2"
    for path in (database, forecasts, intents, screenshots / "images"):
        path.parent.mkdir(parents=True, exist_ok=True)
    (screenshots / "images").mkdir()
    shutil.copyfile(gw1_database, database)
    shutil.copyfile(FROZEN_FORECASTS, forecasts)
    pq.write_table(
        pa.table({"table_category": ["captaincy", "other", "transfer_pairs", "wildcard_squad"]}),
        intents,
    )
    for tracked in ("src/fplagent_llm/tool_contracts.py", "reports/2026-27-rules-audit.md"):
        (root / tracked).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / tracked, root / tracked)
    for split, count in SCREENSHOT_ROWS.items():
        rows = [_screenshot_row(split, index) for index in range(count)]
        for row in rows:
            (screenshots / row["messages"][1]["content"][0]["path"]).write_bytes(b"png")
        (screenshots / f"sft_{split}.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
        )
    monkeypatch.setattr(conversation_corpus, "ROOT", root)
    monkeypatch.setattr(conversation_corpus, "GENERATED", screenshots.parent)
    return database


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_scenario_group_split_is_exactly_eighty_ten_ten() -> None:
    assert Counter(_split_for_group(index) for index in range(100)) == {
        "train": 80,
        "validation": 10,
        "test": 10,
    }


def test_tool_arguments_are_checked_against_runtime_contracts() -> None:
    validate_tool_arguments(
        "get_player_forecasts",
        {
            "player_ids": [73],
            "start_event": 1,
            "horizon": 12,
            "as_of": "2026-08-02T10:02:54+00:00",
        },
    )
    with pytest.raises(ValueError, match="at most 12"):
        validate_tool_arguments(
            "get_player_forecasts",
            {
                "player_ids": [73],
                "start_event": 1,
                "horizon": 13,
                "as_of": "2026-08-02T10:02:54+00:00",
            },
        )
    with pytest.raises(ValueError, match="unknown fields"):
        validate_tool_arguments(
            "get_manager_state",
            {
                "manager_id": 1,
                "as_of": "2026-08-02T10:02:54+00:00",
                "invented": True,
            },
        )


def test_full_conversation_corpus_is_balanced_grounded_and_reproducible(
    tmp_path: Path,
    corpus_database: Path,
) -> None:
    output = tmp_path / "corpus"
    first = build_conversation_corpus(corpus_database, output_dir=output, seed=20_260_812)
    second = build_conversation_corpus(corpus_database, output_dir=output, seed=20_260_812)

    assert first["combined_rows"] == 12_000
    assert first["combined_splits"] == {
        "train": 9_600,
        "validation": 1_200,
        "test": 1_200,
    }
    assert first["text"]["families"] == FAMILY_TARGETS
    assert first["text"]["tool_rows"] == 6_720
    assert first["text"]["estimated_tokens"] > 4_000_000
    assert first["text"]["unique_assistant_targets"] >= 9_000
    assert first["text"]["maximum_repeated_assistant_target"] <= 10
    assert first["text"]["near_eval_max_similarity"] < 0.94
    assert first["community_content_copied_into_targets"] is False
    assert first["text_files"] == second["text_files"]
    assert first["combined_files"] == second["combined_files"]
    assert first["manifest"] == second["manifest"]

    manifest = _rows(output / "text_manifest.jsonl")
    assert len(manifest) == 10_800
    group_splits: dict[str, set[str]] = defaultdict(set)
    for row in manifest:
        group_splits[row["scenario_group"]].add(row["split"])
    assert len(group_splits) == 1_080
    assert all(len(splits) == 1 for splits in group_splits.values())

    train_rows = _rows(output / "combined_train.jsonl")
    assert len(train_rows) == 9_600
    assert Counter(row["metadata"]["family"] for row in train_rows)["multimodal"] == 960
    image_rows = [
        row
        for row in train_rows
        if any(
            isinstance(message.get("content"), list)
            for message in row["messages"]
        )
    ]
    assert len(image_rows) == 960
    for row in image_rows[:10]:
        image_part = row["messages"][1]["content"][0]
        assert image_part["type"] == "image"
        assert (output / image_part["path"]).resolve().exists()

    for name, details in first["combined_files"].items():
        payload = (output / f"combined_{name}.jsonl").read_bytes()
        assert hashlib.sha256(payload).hexdigest() == details["sha256"]


def _priced(context, unaffordable_ids: set[int]):
    players = tuple(
        replace(player, price=99.0) if player.player_id in unaffordable_ids else player
        for player in context.players
    )
    return replace(
        context,
        players=players,
        players_by_id={player.player_id: player for player in players},
    )


def test_transfer_scenario_skips_a_player_with_no_affordable_replacement(
    corpus_database: Path,
) -> None:
    # Group 4 is a transfer evaluation. Mid-season the cheapest player in a position
    # can be the one chosen to sell, which used to end in a modulo by zero.
    context = load_corpus_context(corpus_database)
    group, variant, seed = 4, 0, 20_260_812
    squad = _squad_for(context, {}, group, seed)
    owned_ids = {player.player_id for player in squad.players}
    owned = [player for player in squad.players if player.player_id in context.forecasts_by_player]
    first_choice = context.players_by_id[owned[(group + variant) % len(owned)].player_id]
    same_position = {
        player.player_id
        for player in context.players
        if player.position == first_choice.position and player.player_id not in owned_ids
    }

    user, _, exchanges, subtype, _ = _tool_scenario(
        _priced(context, same_position), group, variant, seed, {}
    )

    assert subtype == "transfer_evaluation"
    arguments = next(call for name, call, _ in exchanges if name == "evaluate_transfers")
    sold = context.players_by_id[arguments["transfers"][0]["player_out_id"]]
    assert sold.player_id in owned_ids
    assert sold.position != first_choice.position
    assert sold.name in user

    everyone_else = {player.player_id for player in context.players} - owned_ids
    with pytest.raises(ValueError, match="no affordable transfer"):
        _tool_scenario(_priced(context, everyone_else), group, variant, seed, {})
