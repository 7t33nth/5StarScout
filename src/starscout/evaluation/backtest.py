"""Проход по сезонам вперёд во времени."""
import numpy as np
import pandas as pd

from ..config import CUTOFF, HORIZON, MAX_AGE, MIN_MINUTES, PRICE_MAX, PRICE_MIN, SEASONS
from ..guard import check_test_seasons
from ..models import ridge


def walk_forward(df: pd.DataFrame, sets: dict[str, list[str]], horizon: int = HORIZON,
                 min_minutes: int = MIN_MINUTES, test_seasons: list[int] | None = None,
                 make_model=ridge) -> tuple[pd.DataFrame, list[dict]]:
    """Для каждого тестового сезона учит модели только на прошлом и делает прогноз.

    Возвращает прогнозы по кандидатам и описание каждого разбиения по датам.
    """
    if test_seasons is None:
        test_seasons = list(range(min(SEASONS) + horizon, max(SEASONS) + 1))
    check_test_seasons(test_seasons)  # предохранитель экзамена
    fut, fut_date = f"price_{horizon}y", f"date_{horizon}y"
    d = df[df[fut].notna() & df.price_now.notna()].copy()
    d["y"] = np.log(d[fut] / d.price_now)
    train_pool = d[(d.age <= MAX_AGE) & (d.minutes >= min(600, min_minutes)) & d.price_now.between(3e5, 2e7)]
    cand = d[(d.age <= MAX_AGE) & (d.minutes >= min_minutes) & d.price_now.between(PRICE_MIN, PRICE_MAX)]
    preds, folds = [], []
    for t in test_seasons:
        cutoff = pd.Timestamp(f"{t}-{CUTOFF}")
        # Главное правило: цель обучающего примера была известна строго до даты решения
        train = train_pool[(train_pool.season + horizon <= t) & (train_pool[fut_date] < cutoff)].copy()
        test = cand[cand.season == t].copy()
        assert train[fut_date].max() < cutoff and train.season.max() < t, "Утечка из будущего"
        train["y"] -= train.groupby("season").y.transform("median")
        for name, cols in sets.items():
            test[name] = make_model().fit(train[cols], train.y).predict(test[cols])
        folds.append({"test_season": season_label(t), "prediction_cutoff": str(cutoff.date()),
                      "train_seasons": [season_label(s) for s in sorted(train.season.unique())],
                      "train_rows": len(train), "train_max_label_date": str(train[fut_date].max().date()),
                      "candidates": len(test)})
        preds.append(test.assign(growth=test[fut] / test.price_now, future=test[fut]))
    return pd.concat(preds, ignore_index=True), folds


def season_label(end_year: int) -> str:
    """2018 -> «2017/18»."""
    return f"{int(end_year) - 1}/{int(end_year) % 100:02d}"
