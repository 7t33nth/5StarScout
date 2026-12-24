"""Предохранитель экзамена."""
import subprocess

import pandas as pd
import pytest

from starscout.data.prices import attach_prices
from starscout.evaluation.backtest import walk_forward
from starscout.guard import ExamLockedError, check_test_seasons, protocol_frozen


def make_repo(path, tag: str | None = None):
    """Пустой временный репозиторий, при необходимости с тегом."""
    def run(*args):
        subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)

    run("init", "-q")
    run("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
        "commit", "-q", "--allow-empty", "-m", "тест")
    if tag:
        run("-c", "tag.gpgsign=false", "tag", tag)
    return path


@pytest.mark.parametrize("season", [2023, 2024])
def test_exam_season_is_locked_without_tag(tmp_path, season):
    with pytest.raises(ExamLockedError):
        check_test_seasons([2022, season], repo=make_repo(tmp_path))


def test_development_seasons_are_open(tmp_path):
    check_test_seasons([2020, 2021, 2022], repo=make_repo(tmp_path))


def test_tag_opens_exam(tmp_path):
    repo = make_repo(tmp_path, "protocol-frozen")
    assert protocol_frozen(repo)
    check_test_seasons([2023, 2024], repo=repo)


def test_similar_tag_does_not_open_exam(tmp_path):
    assert not protocol_frozen(make_repo(tmp_path, "protocol-frozen-draft"))


def test_not_a_repository_means_locked(tmp_path):
    assert not protocol_frozen(tmp_path / "нет такой папки")


@pytest.mark.parametrize("season", [2023, 2024])
def test_backtest_refuses_exam_season(monkeypatch, season):
    monkeypatch.setattr("starscout.guard.protocol_frozen", lambda repo=None: False)
    with pytest.raises(ExamLockedError):
        walk_forward(pd.DataFrame(), {}, test_seasons=[season])


def test_future_prices_of_exam_seasons_stay_empty():
    df = pd.DataFrame({"season": [2022, 2023, 2024], "player_id": [1, 1, 1]})
    dates = pd.to_datetime([f"{y}-07-01" for y in range(2021, 2028)]).astype("datetime64[ns]")
    prices = pd.DataFrame({"player_id": 1, "price_date": dates, "value": range(1, 8)})
    out = attach_prices(df, prices, unlocked=False).set_index("season")
    future = ["price_1y", "price_2y", "price_3y", "date_1y", "date_2y", "date_3y"]
    assert out.loc[[2023, 2024], future].isna().all().all()
    assert out.loc[[2023, 2024], ["price_prev", "price_now"]].notna().all().all()
    assert out.loc[2022, "price_2y"] == 4
    opened = attach_prices(df, prices, unlocked=True).set_index("season")
    assert opened.loc[2023, "price_2y"] == 5
