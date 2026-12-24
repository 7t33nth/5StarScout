"""Код экзамена проверяется только на искусственных данных."""
import hashlib

import numpy as np
import pandas as pd
import pytest

from starscout.config import METRICS
from starscout.data.prices import attach_prices
from starscout.evaluation.analysis import analysis_report
from starscout.evaluation.exam import (
    ExamAlreadyRunError,
    ExamDataError,
    check_exam_files,
    missing_outcomes,
    run_exam,
    to_markdown,
    verdict,
)
from starscout.features.build import add_features
from starscout.guard import ExamLockedError


def synthetic(players: int = 120) -> pd.DataFrame:
    """Сезоны 2018-2024: рост цены зависит от метрики npxg, чтобы было что находить."""
    rng = np.random.default_rng(0)
    seasons = pd.DataFrame([
        {"season": s, "player_id": p, "name": f"p{p}", "pos": ["DF", "MF", "FW"][p % 3],
         "league": ["A", "B"][p % 2], "club": f"club{p % 6}", "age": 19 + p % 6, "minutes": 1500, "starts": 15,
         "touch_share": 1.0, **{m: rng.random() for m in METRICS}}
        for s in range(2018, 2025) for p in range(players)])
    skill = seasons.groupby("player_id").npxg.mean()
    prices = []
    for p in range(players):
        value = 2e6
        for year in range(2016, 2028):
            prices.append({"player_id": p, "price_date": pd.Timestamp(f"{year}-07-01"), "value": value})
            value = float(np.clip(value * np.exp((skill[p] - 0.5) + rng.normal(0, 0.2)), 6e5, 9e6))
    prices = pd.DataFrame(prices).astype({"price_date": "datetime64[ns]"})
    return add_features(attach_prices(seasons, prices, unlocked=True))


@pytest.fixture()
def unlocked(monkeypatch):
    monkeypatch.setattr("starscout.guard.protocol_frozen", lambda repo=None: True)


def test_locked_exam_does_not_even_load_data(monkeypatch, tmp_path):
    monkeypatch.setattr("starscout.guard.protocol_frozen", lambda repo=None: False)

    def load():
        raise AssertionError("данные не должны читаться")

    with pytest.raises(ExamLockedError):
        run_exam(load, report=tmp_path / "exam.md")
    assert not list(tmp_path.iterdir())


def test_exam_runs_once(unlocked, tmp_path):
    report = tmp_path / "exam.md"
    result = run_exam(synthetic, report=report)
    assert [f["test_season"] for f in result["folds"]] == ["2022/23", "2023/24"]
    assert all(f["train_max_label_date"] < f["prediction_cutoff"] for f in result["folds"])
    assert result["verdict"] in report.read_text(encoding="utf-8")
    assert report.with_suffix(".json").exists()
    assert "## Кандидаты без оценки" in to_markdown(result)
    result["missing_outcomes"] = {"2022/23": [{"name": "Игрок", "club": "Клуб"}]}
    assert "- 2022/23: 1.\n  - Игрок (Клуб)" in to_markdown(result)
    with pytest.raises(ExamAlreadyRunError):
        run_exam(synthetic, report=report)


def test_exam_accepts_only_protocol_files(tmp_path):
    data, manual = tmp_path / "s6.csv", tmp_path / "manual_matches.csv"
    data.write_bytes(b"a;b")
    expected = {data.name: hashlib.sha256(b"a;b").hexdigest()}
    check_exam_files(tmp_path, manual, expected)
    manual.write_text("player,born,player_id")
    with pytest.raises(ExamDataError):
        check_exam_files(tmp_path, manual, expected)
    manual.unlink()
    data.write_bytes(b"a;c")
    with pytest.raises(ExamDataError):
        check_exam_files(tmp_path, manual, expected)


def test_players_without_outcome_are_listed():
    df = synthetic()
    cand = df[(df.season == 2023) & df.price_now.between(5e5, 1e7)]
    lost = cand.index[0]
    df.loc[lost, "price_2y"] = None
    missing = missing_outcomes(df, (2023,))
    assert missing == {"2022/23": [{"name": df.name[lost], "club": df.club[lost]}]}


def test_verdict():
    assert verdict(2, 2) == "Гипотеза поддержана"
    assert verdict(1, 2) == "Результат неоднозначный"
    assert verdict(0, 2) == "Гипотеза не подтвердилась"


def test_analysis_uses_only_development_seasons(monkeypatch):
    monkeypatch.setattr("starscout.guard.protocol_frozen", lambda repo=None: False)
    df = synthetic()
    report = analysis_report(df)
    assert "LightGBM" in report
    changed = df.copy()
    changed.loc[changed.season > 2022, ["price_2y", "npxg", "z_npxg"]] = 1.0
    assert analysis_report(changed) == report
