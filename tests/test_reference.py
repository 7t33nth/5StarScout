"""Перенесённый код даёт те же числа, что и пробный прогон (допуск 0,001).

При первом запуске скачивает S1 и S2 в data/raw (около 60 МБ).
"""
import json
from pathlib import Path

import pytest

from starscout.evaluation.report import run_backtest

REFERENCE = json.loads((Path(__file__).parent / "reference_pilot.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def report():
    return run_backtest()


def assert_close(actual, expected, where="отчёт"):
    """Сравнивает вложенные словари и списки: числа с допуском, остальное точно."""
    if isinstance(expected, dict):
        assert set(expected) <= set(actual), where
        for key, value in expected.items():
            assert_close(actual[key], value, f"{where}.{key}")
    elif isinstance(expected, list):
        assert len(actual) == len(expected), where
        for i, (a, e) in enumerate(zip(actual, expected, strict=True)):
            assert_close(a, e, f"{where}[{i}]")
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, abs=0.001, nan_ok=True), where
    else:
        assert actual == expected, where


def test_candidates(report):
    assert [f["candidates"] for f in report["folds"]] == [328, 352, 341]


def test_mean_spearman(report):
    assert list(report["mean_spearman"].values()) == pytest.approx([0.220, 0.249, 0.273, 0.318], abs=0.001)


@pytest.mark.parametrize("part", list(REFERENCE))
def test_same_as_pilot(report, part):
    assert_close(report[part], REFERENCE[part], part)
