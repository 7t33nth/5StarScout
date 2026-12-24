"""Расчётная оценка, когда свежих оценок Transfermarkt нет (план, §6).

Модель по старой оценке, возрасту и сыгранному сезону угадывает сегодняшнюю оценку.
Учится только на прошлых сезонах.
"""
import numpy as np
import pandas as pd

from ..config import CUTOFF, MAX_AGE, MIN_MINUTES, PRICE_MAX, PRICE_MIN, SEASONS
from ..data.prices import price_at
from ..evaluation.metrics import mean_ic
from ..features.build import add_features, feature_sets
from ..models import ridge

DERIVED = ("log_price", "price_growth", "no_prev_price", "club_price")


def old_prices(df: pd.DataFrame, prices: pd.DataFrame, years: int) -> pd.Series:
    """Последняя оценка, известная years лет назад от даты решения."""
    return price_at(df, prices, -years).value.reindex(df.index)


def estimate_season(df: pd.DataFrame, old: pd.Series, season: int) -> pd.Series:
    """Расчётная оценка игроков сезона season по их старым оценкам old."""
    stats = [c for c in list(feature_sets(df).values())[-1] if c not in DERIVED]
    features = df[stats].assign(log_old=np.log(old))
    train = old.notna() & df.price_now.notna() & (df.season < season)
    test = old.notna() & (df.season == season)
    model = ridge().fit(features[train], np.log(df.price_now[train] / old[train]))
    return pd.Series(old[test].to_numpy() * np.exp(model.predict(features[test])), index=df.index[test])


def replace_price(df: pd.DataFrame, old: pd.Series, season: int) -> pd.DataFrame:
    """Подменяет оценки выбранного сезона расчётными и пересчитывает признаки.

    «Прошлой» оценкой становится последняя настоящая: других у нас в этом случае нет.
    """
    out = df.drop(columns=[c for c in df if c.startswith(("z_", "pos_", "league_")) or c in DERIVED])
    rows = out.season == season
    out.loc[rows, "price_prev"] = old[rows]
    out.loc[rows, "price_now"] = estimate_season(df, old, season).reindex(out.index[rows])
    return add_features(out)


def ranking_with_estimates(df: pd.DataFrame, prices: pd.DataFrame, years_old: int) -> float:
    """Средняя корреляция полной модели, если в тестовом сезоне вместо свежей оценки расчётная.

    years_old = 0 — свежие оценки. Кандидаты и рост цены всегда берутся по настоящим оценкам.
    """
    df = df[df.season.isin(SEASONS)].reset_index(drop=True)
    columns = list(feature_sets(df).values())[-1]
    old = old_prices(df, prices, years_old) if years_old else None
    pool = df[df.price_2y.notna() & df.price_now.notna() & (df.age <= MAX_AGE)]
    results = []
    for season in range(min(SEASONS) + 2, max(SEASONS) + 1):
        train = pool[(pool.season + 2 <= season) & (pool.date_2y < pd.Timestamp(f"{season}-{CUTOFF}"))
                     & (pool.minutes >= 600) & pool.price_now.between(3e5, 2e7)]
        target = np.log(train.price_2y / train.price_now)
        model = ridge().fit(train[columns], target - target.groupby(train.season).transform("median"))
        test = pool[(pool.season == season) & (pool.minutes >= MIN_MINUTES)
                    & pool.price_now.between(PRICE_MIN, PRICE_MAX)]
        inputs = test
        if years_old:
            changed = replace_price(df, old, season)
            inputs = changed.loc[test.index]
            inputs = inputs[inputs.price_now.notna()]
        results.append(pd.DataFrame({
            "season": season, "y": np.log(test.price_2y / test.price_now).loc[inputs.index],
            "m": model.predict(inputs.reindex(columns=columns, fill_value=0))}))
    return mean_ic(pd.concat(results, ignore_index=True), "m")
