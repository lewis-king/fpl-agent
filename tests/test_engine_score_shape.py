import numpy as np
import pytest

from fplagent_engine.distribution_calibration import discrete_crps
from fplagent_engine.score_shape import SCORES, fit_shapes, metrics, tilted_pmfs


def test_tilt_preserves_mean_dnp_and_real_blank_atoms():
    base = np.full(len(SCORES), 0.0001)
    base[np.flatnonzero(SCORES == 2)] = 0.7
    base[np.flatnonzero(SCORES == 8)] = 0.2
    base[np.flatnonzero(SCORES == 16)] = 0.1
    means = np.array([0.0, 2.0, 6.0, 8.0])
    plays = np.array([0.0, 0.5, 0.95, 1.0])
    mass = tilted_pmfs(means, plays, base)
    np.testing.assert_allclose(mass.sum(axis=1), 1)
    np.testing.assert_allclose(mass @ SCORES, means, atol=1e-8)
    assert mass[0, SCORES == 0] == 1
    assert mass[2, SCORES == 2] > 0.1  # High xP does not move the two-point atom upwards.
    assert mass[2, SCORES == 0] >= 0.05


@pytest.mark.parametrize(
    "mean,play", [(5.0, 0.0), (0.0, -1.0), (0.0, 1.1), (float("nan"), 1.0), (50.0, 1.0)]
)
def test_invalid_probabilities_or_means_fail_closed(mean, play):
    with pytest.raises(ValueError):
        tilted_pmfs(np.array([mean]), np.array([play]), np.ones(len(SCORES)))


def test_sparse_crps_keeps_distance_and_scores_outside_support():
    assert discrete_crps({"0": 0.5, "10": 0.5}, 5) == pytest.approx(2.5)
    assert discrete_crps({"2": 1}, 5) == pytest.approx(3)
    assert discrete_crps({"2": 1}, -1.5) == pytest.approx(3.5)
    mass = np.zeros((1, len(SCORES)))
    mass[0, SCORES == 2] = 1
    assert metrics(mass, np.array([42]))["crps"] == 40


def test_shape_training_never_consumes_test_or_later_seasons():
    rows = [
        {
            "season": season,
            "position": p,
            "target_minutes": 90,
            "fixture_count": 1,
            "p_play": 0.9,
            "expected_points": 3,
            "target_points": points,
        }
        for season, points in [("2023-24", 2), ("2024-25", 20)]
        for p in ("GK", "DEF", "MID", "FWD")
        for _ in range(110)
    ]
    fitted = fit_shapes(rows, before_season="2024-25")
    assert fitted["training_seasons"] == ["2023-24"]
    assert all(p["rows"] == 110 for p in fitted["positions"].values())
    assert fitted["positions"]["MID"]["probabilities"][int(2 - SCORES[0])] > 0.8


def test_diagnostic_activation_requires_all_declared_gates(tmp_path):
    import json

    from fplagent_engine.score_shape import activate_marginal_diagnostics

    path = tmp_path / "replay.json"
    path.write_text(json.dumps({"version": "score_shape_v1", "checks": {"means_preserved": True}}))
    with pytest.raises(ValueError, match="gates"):
        activate_marginal_diagnostics(replay_path=path, output_path=tmp_path / "artifact.json")


def test_missing_optional_shape_artifact_falls_back_with_explicit_label(monkeypatch, tmp_path):
    from fplagent_engine import distribution_calibration, score_shape

    artifact = tmp_path / "artifact.json"
    artifact.write_text("{}")
    monkeypatch.setattr(score_shape, "ARTIFACT", artifact)
    monkeypatch.setattr(score_shape, "RESULT", tmp_path / "missing-replay.json")
    monkeypatch.setattr(score_shape, "production_score_shapes", lambda: None)
    monkeypatch.setattr(
        distribution_calibration, "empirical_points_pmf", lambda *a, **k: {"0": 1.0}
    )
    monkeypatch.setattr(score_shape, "sha256_file", lambda _: "legacy-hash")
    value = score_shape.frozen_score_distribution(
        {"expected_points": 0, "p_play": 0.0, "p_dnp": None, "position": "MID", "fixture_count": 1}
    )
    assert value["distribution_policy_authority"] is False
    assert value["distribution_fallback"] == "artifact_stale_or_invalid"
    assert value["points_pmf"] == {"0": 1.0}


def test_shape_artifact_survives_the_weekly_feature_rebuild(monkeypatch, tmp_path):
    import json

    from fplagent_engine import score_shape

    replay = tmp_path / "replay.json"
    replay.write_text("{}")
    flat = [1.0 / len(SCORES)] * len(SCORES)
    artifact = tmp_path / "artifact.json"
    artifact.write_text(json.dumps({
        "version": "mean_preserving_score_atoms_v1",
        "authority": "marginal_diagnostics_only",
        "calibration": {"trained_before": "2026-27",
                        "positions": {"MID": {"probabilities": flat}}},
        "backtest_sha256": score_shape.sha256_file(score_shape.BACKTEST_FORECAST),
        "features_sha256": "hash from before this week's rows were added",
        "replay_path": str(replay),
        "replay_sha256": score_shape.sha256_file(replay),
    }))
    monkeypatch.setattr(score_shape, "ARTIFACT", artifact)
    monkeypatch.setattr(score_shape, "RESULT", replay)
    monkeypatch.setattr(score_shape, "production_score_shapes", lambda: None)
    score_shape._load_artifact.cache_clear()
    value = score_shape.frozen_score_distribution(
        {"expected_points": 5.0, "p_play": 0.95, "p_dnp": None, "position": "MID",
         "fixture_count": 1}
    )
    score_shape._load_artifact.cache_clear()
    assert "distribution_fallback" not in value
    assert value["distribution_version"] == "mean_preserving_score_atoms_v1"


def _history(count=600):
    """Midfielders forecast near six who blank, return or haul in fixed shares."""
    rows = []
    for index in range(count):
        points = 2 if index % 10 < 4 else (14 if index % 10 == 9 else 7)
        rows.append({
            "season": "2025-26", "position": "MID", "target_minutes": 90, "fixture_count": 1,
            "p_play": 1.0, "expected_points": 6.0, "target_points": points,
        })
    return rows


def test_banded_shape_keeps_the_mean_without_inventing_unseen_scores():
    from fplagent_engine.score_shape import banded_pmf, fit_banded_shapes

    rows = _history() + [
        {**row, "position": position} for position in ("GK", "DEF", "FWD") for row in _history()
    ]
    shape = fit_banded_shapes(rows, before_season="2026-27")["positions"]["MID"]
    mass = banded_pmf(6.4, shape)
    assert mass.sum() == pytest.approx(1)
    assert mass @ SCORES == pytest.approx(6.4, abs=1e-6)
    # The one-shape tilt gave a six-point midfielder a 5% chance of 20 or more.
    assert mass[SCORES > 14].sum() == 0
    assert mass[SCORES < 2].sum() == 0
    assert 0.3 < mass[SCORES <= 2].sum() < 0.45
    assert banded_pmf(20.0, shape) is None  # Outside every score seen: caller falls back.


def test_forecast_distribution_uses_the_banded_shape(monkeypatch):
    from fplagent_engine import score_shape

    rows = [{**row, "position": p} for p in ("GK", "DEF", "MID", "FWD") for row in _history()]
    shapes = score_shape.fit_banded_shapes(rows, before_season="2026-27")["positions"]
    monkeypatch.setattr(score_shape, "production_score_shapes", lambda: shapes)
    monkeypatch.setattr(score_shape, "sha256_file", lambda _: "hash")
    value = score_shape.frozen_score_distribution(
        {"expected_points": 5.4, "p_play": 0.9, "p_dnp": None, "position": "MID",
         "fixture_count": 1}
    )
    pmf = value["points_pmf"]
    assert value["distribution_version"] == "banded_score_atoms_v1"
    assert "distribution_fallback" not in value
    assert sum(pmf.values()) == pytest.approx(1)
    assert sum(int(score) * mass for score, mass in pmf.items()) == pytest.approx(5.4, abs=1e-6)
    assert pmf["0"] == pytest.approx(0.1)


def test_method_change_is_scored_as_separate_cohorts():
    from fplagent_engine.distribution_calibration import score_distribution_rows

    rows = [
        {
            "position": "MID",
            "decision_role": "captain",
            "actual_points": 2,
            "expected_points": 2,
            "points_pmf": {"2": 1.0},
            "distribution_source": source,
        }
        for source in ("old", "new")
    ]
    result = score_distribution_rows(rows)
    assert set(result["by_distribution_source"]) == {"old", "new"}
    assert result["by_distribution_source"]["new"]["rows"] == 1
