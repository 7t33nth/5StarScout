"""Метрики из протокола, §5."""
import numpy as np
import pandas as pd

from ..config import TOP_SHARE


def spearman(a: pd.Series, b: pd.Series) -> float:
    """Ранговая корреляция: насколько прогноз расставляет игроков в том же порядке, что и жизнь."""
    return float(a.rank().corr(b.rank()))


def top(g: pd.DataFrame, col: str) -> pd.DataFrame:
    """Верхние 10% списка по прогнозу col."""
    return g.nlargest(max(1, round(len(g) * TOP_SHARE)), col)


def season_metrics(pred: pd.DataFrame, names: list[str]) -> pd.DataFrame:
    rows = []
    for t, g in pred.groupby("season"):
        rows.append({"season": t, "model": "все кандидаты", "n": len(g),
                     "sum_ratio": g.future.sum() / g.price_now.sum(), "median": g.growth.median(),
                     "doubled": (g.growth >= 2).mean(), "declined": (g.growth < 1).mean()})
        for m in names:
            k = top(g, m)
            gain = (k.future - k.price_now).sort_values(ascending=False)
            rest = k.drop(index=gain.index[0])  # без самого удачного игрока
            rows.append({"season": t, "model": m, "n": len(k), "spearman": spearman(g[m], g.y),
                         "sum_ratio": k.future.sum() / k.price_now.sum(), "median": k.growth.median(),
                         "doubled": (k.growth >= 2).mean(), "declined": (k.growth < 1).mean(),
                         "sum_ratio_wo_best": rest.future.sum() / rest.price_now.sum()})
    return pd.DataFrame(rows)


def mean_ic(pred: pd.DataFrame, col: str) -> float:
    """Средняя по сезонам корреляция, сезоны весят одинаково."""
    return float(np.mean([spearman(g[col], g.y) for _, g in pred.groupby("season")]))


def paired_bootstrap(pred: pd.DataFrame, a: str, b: str, by: str, n: int = 1000, seed: int = 1) -> dict:
    """Разница средних сезонных корреляций. Пересэмплируем целиком игроков или клубы."""
    rng = np.random.default_rng(seed)
    groups = {k: v.to_numpy() for k, v in pred.groupby(by).groups.items()}
    keys = np.array(list(groups), dtype=object)
    diffs = []
    for _ in range(n):
        s = pred.loc[np.concatenate([groups[k] for k in rng.choice(keys, len(keys))])]
        diffs.append(mean_ic(s, a) - mean_ic(s, b))
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return {"diff": mean_ic(pred, a) - mean_ic(pred, b), "lo": float(lo), "hi": float(hi),
            "share_positive": float(np.mean(np.array(diffs) > 0))}


def pair_accuracy(pred: pd.DataFrame, col: str) -> float:
    """Из двух случайных кандидатов сезона: как часто модель верно назовёт того, кто вырастет сильнее."""
    good = total = 0
    for _, g in pred.groupby("season"):
        s = np.sign(np.subtract.outer(g[col].values, g[col].values))
        y = np.sign(np.subtract.outer(g.y.values, g.y.values))
        mask = np.triu(y != 0, 1)
        good, total = good + (s[mask] == y[mask]).sum(), total + mask.sum()
    return float(good / total)
