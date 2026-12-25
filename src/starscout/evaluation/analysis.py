"""Разбор моделей на сезонах разработки: вторая модель, разрезы, вклад признаков, промахи."""
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from ..config import MAX_AGE, METRICS, SEASONS
from ..features.build import feature_sets
from ..models import ridge
from .backtest import walk_forward
from .metrics import mean_ic, spearman, top


def lightgbm_model() -> LGBMRegressor:
    """Маленькие деревья: обучающих строк всего несколько тысяч. Параметры по тестовым сезонам не подбирались."""
    return LGBMRegressor(n_estimators=200, learning_rate=0.02, num_leaves=7, min_child_samples=40,
                         subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=0,
                         deterministic=True, force_row_wise=True, verbose=-1)


def predictions(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Прогнозы бейзлайна и полной модели (ridge и LightGBM) на сезонах разработки."""
    df = df[df.season.isin(SEASONS)]
    sets = feature_sets(df)
    names = list(sets)
    chosen = {"бейзлайн": sets[names[1]], "ridge": sets[names[-1]]}
    pred, _ = walk_forward(df, chosen)
    boosted, _ = walk_forward(df, {"LightGBM": sets[names[-1]]}, make_model=lightgbm_model)
    keys = ["season", "player_id"]
    return pred.merge(boosted[keys + ["LightGBM"]], on=keys, validate="one_to_one"), ["бейзлайн", "ridge", "LightGBM"]


def slice_table(pred: pd.DataFrame, names: list[str], column: str, min_players: int = 20) -> pd.DataFrame:
    """Средняя по сезонам корреляция внутри группы. Маленькие «сезон × группа» пропускаются."""
    rows = []
    for value, group in pred.groupby(column, observed=True):
        seasons = [g for _, g in group.groupby("season") if len(g) >= min_players]
        if seasons:
            used = pd.concat(seasons)
            rows.append({column: value, "n": len(used)} | {m: mean_ic(used, m) for m in names})
    return pd.DataFrame(rows)


def contributions(df: pd.DataFrame) -> pd.DataFrame:
    """Насколько признак двигает прогноз: ridge на стандартизованных данных, обучение на сезонах разработки."""
    d = df[df.season.isin(SEASONS) & df.price_2y.notna() & df.price_now.notna()]
    d = d[(d.age <= MAX_AGE) & (d.minutes >= 600) & d.price_now.between(3e5, 2e7)]
    columns = list(feature_sets(d).values())[-1]
    target = np.log(d.price_2y / d.price_now)
    target -= target.groupby(d.season).transform("median")
    model = ridge().fit(d[columns], target)
    weights = pd.Series(model[-1].coef_, index=columns)
    return pd.DataFrame({"feature": weights.index, "weight": weights.values}).sort_values(
        "weight", key=abs, ascending=False)


def clip_check(df: pd.DataFrame, limits: tuple[float, ...] = (2, 3, 5, np.inf)) -> pd.DataFrame:
    """Точность полной модели при разных границах z-оценки, только на сезонах разработки."""
    df = df[df.season.isin(SEASONS)]
    regular = df[df.minutes >= 600].groupby(["season", "pos"])[METRICS]
    mean, std = regular.mean(), regular.std()
    index = pd.MultiIndex.from_frame(df[["season", "pos"]])
    raw = {c: (df[c].values - mean[c].reindex(index).values) / std[c].reindex(index).values for c in METRICS}
    columns = list(feature_sets(df).values())[-1]
    rows = []
    for limit in limits:
        clipped = df.assign(**{f"z_{c}": np.clip(values, -limit, limit) for c, values in raw.items()})
        pred, _ = walk_forward(clipped, {"model": columns})
        name = "без обрезки" if np.isinf(limit) else f"±{limit:g}"
        rows.append({"граница": name, "корреляция": float(mean_ic(pred, "model"))})
    return pd.DataFrame(rows)


def misses(pred: pd.DataFrame, col: str = "ridge") -> tuple[pd.DataFrame, pd.DataFrame]:
    """Верх списка модели: сравнение удач (рост вдвое) и промахов (подешевели), плюс сезонные корреляции."""
    best = pd.concat([top(g, col) for _, g in pred.groupby("season")])
    outcome = pd.Series("остальные", index=best.index).mask(best.growth >= 2, "выросли вдвое").mask(
        best.growth < 1, "подешевели")
    profile = best.groupby(outcome)[["age", "minutes", "price_now", "price_growth"]].median()
    profile.insert(0, "n", best.groupby(outcome).size())
    by_season = pd.DataFrame([{"season": t, col: spearman(g[col], g.y)} for t, g in pred.groupby("season")])
    return profile, by_season


def table(df: pd.DataFrame, digits: int = 3) -> list[str]:
    def fmt(value) -> str:
        return f"{value:.{digits}f}" if isinstance(value, float) else str(value)

    lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    return lines + ["| " + " | ".join(fmt(v) for v in row) + " |" for row in df.itertuples(index=False)]


def analysis_report(df: pd.DataFrame) -> str:
    pred, names = predictions(df)
    pred["age_group"] = pd.cut(pred.age, [0, 20, 22, 25], labels=["до 20", "21-22", "23-25"])
    md = ["# Разбор моделей (сезоны разработки, данные S6)", "", "## Ridge против LightGBM", ""]
    md += table(pd.DataFrame([{"модель": m, "корреляция": mean_ic(pred, m)} for m in names]))
    for column, title in (("league", "Лиги"), ("pos", "Позиции"), ("age_group", "Возраст")):
        md += ["", f"## {title}", ""] + table(slice_table(pred, names, column))
    md += ["", "## Вклад признаков (ridge, 10 самых сильных)", ""] + table(contributions(df).head(10))
    profile, _ = misses(pred)
    md += ["", "## Граница z-оценки (в модели v1 стоит ±3)", ""] + table(clip_check(df))
    md += ["", "## Верхние 10% прогноза: удачи и промахи (медианы)", ""]
    md += table(profile.reset_index(names="исход"), digits=1)
    return "\n".join(md) + "\n"
