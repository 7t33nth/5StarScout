"""Тесты чисел для раздела «Как это работает»."""
import numpy as np
import pandas as pd
import pytest

from starscout.config import ADVANCED, METRICS
from starscout.features.build import feature_sets
from starscout.service.explain import contributions, funnel, group_of


def test_every_model_feature_has_a_group():
    """Ни один признак полной модели не выпадает из разбора балла."""
    frame = pd.DataFrame(columns=["age", "pos_DF", "pos_FW", "league_La Liga"])
    for column in list(feature_sets(frame).values())[-1]:
        assert group_of(column)
    assert set(ADVANCED) <= set(METRICS)
    with pytest.raises(KeyError):
        group_of("unknown")


def test_funnel():
    """Каждое условие применяется к тем, кто прошёл предыдущие."""
    found = pd.DataFrame({"age": [20, 30, 21, 22], "minutes": [1000, 2000, 500, 1500],
                          "price_now": [1e6, 1e6, 1e6, 5e7]})
    assert funnel(10, found) == [10, 4, 3, 2, 1]


def test_contributions_add_up_to_score():
    """Начальное значение плюс вклады групп равны баллу модели."""
    rng = np.random.default_rng(1)
    n = 200
    df = pd.DataFrame({"player_id": range(n), "season": np.repeat([2020, 2026], n // 2), "age": rng.integers(18, 25, n),
                       "minutes": rng.integers(900, 3000, n), "price_now": rng.uniform(1e6, 9e6, n),
                       "date_now": pd.Timestamp("2026-06-01")})
    df["price_2y"] = df.price_now * rng.uniform(0.5, 2, n)
    df["date_2y"] = pd.Timestamp("2022-06-01")
    columns = list(feature_sets(pd.DataFrame(columns=["age", "pos_FW", "league_X"])).values())[-1]
    for column in columns:
        if column not in df:
            df[column] = rng.normal(size=n)
    player = int(df[df.season == 2026].player_id.iloc[0])
    start, score, parts = contributions(df, 2026, player)
    assert start + sum(parts.values()) == pytest.approx(score)
