"""Тест на утечку: удаляем всё, что стало известно после даты решения, признаки не меняются."""
import numpy as np
import pandas as pd
import pytest

from starscout.config import CUTOFF, METRICS
from starscout.data.prices import attach_prices
from starscout.features.build import add_features, feature_sets


def synthetic() -> tuple[pd.DataFrame, pd.DataFrame]:
    """40 игроков, сезоны 2018-2022, оценка дважды в год."""
    rng = np.random.default_rng(0)
    rows = [{"season": s, "player_id": p, "pos": ["DF", "MF", "FW"][p % 3], "league": ["A", "B"][p % 2],
             "club": f"club{p % 4}", "age": 20, "minutes": 1500, "starts": 15, "touch_share": 1.0,
             **{m: rng.random() for m in METRICS}} for s in range(2018, 2023) for p in range(40)]
    dates = pd.to_datetime([f"{y}-{d}" for y in range(2016, 2025) for d in ("01-10", "08-01")]).astype("datetime64[ns]")
    prices = pd.DataFrame([{"player_id": p, "price_date": d, "value": float(rng.integers(1, 90)) * 1e5}
                           for p in range(40) for d in dates])
    return pd.DataFrame(rows), prices


def features_of(seasons: pd.DataFrame, prices: pd.DataFrame, season: int) -> pd.DataFrame:
    df = add_features(attach_prices(seasons, prices, unlocked=False))
    columns = feature_sets(df)["полная модель v1"]
    return df[df.season == season].set_index("player_id")[columns].sort_index()


@pytest.mark.parametrize("season", [2019, 2020, 2021])
def test_features_ignore_the_future(season):
    seasons, prices = synthetic()
    cutoff = pd.Timestamp(f"{season}-{CUTOFF}")
    past = features_of(seasons[seasons.season <= season], prices[prices.price_date <= cutoff], season)
    pd.testing.assert_frame_equal(features_of(seasons, prices, season), past)


def test_leak_would_be_noticed():
    """Проверка самой проверки: если убрать и прошлые оценки, признаки обязаны измениться."""
    seasons, prices = synthetic()
    earlier = prices[prices.price_date <= pd.Timestamp("2019-07-15")]
    assert not features_of(seasons, prices, 2021).equals(features_of(seasons, earlier, 2021))
