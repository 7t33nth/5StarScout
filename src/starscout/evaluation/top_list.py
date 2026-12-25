"""Разбор верхушки списка: верхние 10% прогноза у полной модели и у главного бейзлайна.

Разбор задним числом: модель v1, протокол и итог экзамена он не меняет.
Запуск: python -m starscout.evaluation.top_list
"""
import json

import numpy as np
import pandas as pd

from ..config import EXAM_SEASONS, ROOT
from ..features.build import feature_sets
from .backtest import season_label, walk_forward
from .exam import load_exam_data
from .metrics import top

DEV_SEASONS = (2020, 2021, 2022)


def top_stats(groups: list[pd.DataFrame]) -> dict:
    """Итоги для игроков из одной или нескольких верхушек вместе."""
    x = pd.concat(groups)
    return {"players": len(x), "declined": int((x.growth < 1).sum()), "doubled": int((x.growth >= 2).sum()),
            "sum_ratio": round(float(x.future.sum() / x.price_now.sum()), 2),
            "median": round(float(x.growth.median()), 2)}


def by_size(g: pd.DataFrame, cols: tuple[str, str]) -> dict:
    """Та же проверка для верхушек других размеров: доля подешевевших и рост суммы."""
    out = {}
    for share in (0.05, 0.1, 0.2, 0.3):
        out[f"{share:.0%}"] = {key: top_stats([g.nlargest(round(len(g) * share), col)])
                               for key, col in zip(("base", "full"), cols, strict=True)}
    return out


def declined_interval(g: pd.DataFrame, cols: tuple[str, str], n: int = 2000, seed: int = 1) -> list[float]:
    """95% интервал разницы долей подешевевших (полная минус бейзлайн), бутстрэп по игрокам."""
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(n):
        s = g.iloc[rng.integers(0, len(g), len(g))].reset_index(drop=True)
        base, full = (float((top(s, col).growth < 1).mean()) for col in cols)
        diffs.append(full - base)
    return [round(float(v), 2) for v in np.percentile(diffs, [2.5, 97.5])]


def unique_players(g: pd.DataFrame, cols: tuple[str, str]) -> dict:
    """Игроки, попавшие только в одну из двух верхушек."""
    base, full = (top(g, col) for col in cols)
    shared = base.index.intersection(full.index)
    out = {}
    for key, x in (("base", base.drop(shared)), ("full", full.drop(shared))):
        gone = x[x.relegated == 1]
        out[key] = top_stats([x]) | {
            "age": round(float(x.age.mean()), 1), "minutes": int(x.minutes.median()),
            "price": float(x.price_now.median()), "growth_before": round(float(np.exp(x.price_growth.median())), 2),
            "relegated": len(gone), "relegated_declined": int((gone.growth < 1).sum())}
    return out


def relegated(df: pd.DataFrame) -> pd.Series:
    """1, если в следующем сезоне клуба нет в той же лиге. Это известно на дату прогноза.

    Для последнего сезона в таблице следующий неизвестен, там 0.
    """
    present = set(zip(df.season, df.league, df.club, strict=True))
    last = df.season.max()
    return pd.Series([float(s < last and (s + 1, league, club) not in present)
                      for s, league, club in zip(df.season, df.league, df.club, strict=True)], index=df.index)


def main() -> None:
    df = load_exam_data()
    df = df.assign(relegated=relegated(df))
    sets = feature_sets(df)
    names = list(sets)
    base, full = names[1], names[-1]
    pred, _ = walk_forward(df, sets, test_seasons=list(DEV_SEASONS + EXAM_SEASONS))
    tops = {m: {t: top(g, m) for t, g in pred.groupby("season")} for m in (base, full)}
    chart = [{"season": season_label(t), "exam": t in EXAM_SEASONS,
              "base": top_stats([tops[base][t]]), "full": top_stats([tops[full][t]])}
             for t in DEV_SEASONS + EXAM_SEASONS]
    together = {label: {key: top_stats([tops[m][t] for t in seasons]) for key, m in (("base", base), ("full", full))}
                for label, seasons in (("exam", EXAM_SEASONS), ("dev", DEV_SEASONS))}
    exam = {season_label(t): {"by_size": by_size(g, (base, full)),
                              "declined_diff_95": declined_interval(g, (base, full)),
                              "only_in_one_top": unique_players(g, (base, full))}
            for t, g in pred[pred.season.isin(EXAM_SEASONS)].groupby("season")}
    # идея для v2 проверяется только на сезонах разработки
    v2, _ = walk_forward(df, {"v1": sets[full], "v2": sets[full] + ["relegated"]}, test_seasons=list(DEV_SEASONS))
    idea = {season_label(t): {m: round(float(g[m].rank().corr(g.y.rank())), 3) for m in ("v1", "v2")}
            for t, g in v2.groupby("season")}
    out = ROOT / "reports" / "top_list.json"
    out.parent.mkdir(exist_ok=True)
    text = json.dumps({"seasons": chart, "together": together, "exam_details": exam,
                       "v2_relegation_dev": idea},
                      ensure_ascii=False, indent=2)
    out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
