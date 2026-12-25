"""Игроки экзаменационных сезонов для карты на сайте: что выбрала модель и что вышло на самом деле.

Это уже сбывшиеся результаты. Прогнозы замороженной модели v1 пересчитываются так же, как в
evaluation/top_list.py. Ни модель, ни протокол, ни итог экзамена от этого не меняются.
На сайт идёт только категория итога: ни баллов модели, ни точных цен.
"""
import pandas as pd

from ..config import CUTOFF, EXAM_SEASONS, HORIZON, MAX_AGE, MIN_MINUTES, PRICE_MAX, PRICE_MIN
from ..evaluation.backtest import season_label, walk_forward
from ..evaluation.metrics import top
from ..features.build import feature_sets

FULL = "полная модель v1"


def outcome(growth: float) -> str:
    """growth это цена через два года, делённая на цену в день прогноза."""
    if pd.isna(growth):
        return "none"
    if growth < 1:
        return "down"
    return "double" if growth >= 2 else "up"


def exam_rows(df: pd.DataFrame) -> list[dict]:
    """По записи на сезон: все кандидаты в порядке прогноза, в конце те, у кого итог неизвестен."""
    sets = feature_sets(df)
    pred, _ = walk_forward(df, {FULL: sets[FULL]}, test_seasons=list(EXAM_SEASONS))
    seasons = []
    for season in EXAM_SEASONS:
        ranked = pred[pred.season == season].sort_values(FULL, ascending=False, kind="stable")
        picked = set(top(ranked, FULL).player_id)
        # кандидаты без цены через два года: на экзамене их не оценивали, но прятать их нельзя
        lost = df[(df.season == season) & (df.age <= MAX_AGE) & (df.minutes >= MIN_MINUTES)
                  & df.price_now.between(PRICE_MIN, PRICE_MAX) & df[f"price_{HORIZON}y"].isna()]
        players = [_player(r, rank, r.player_id in picked, outcome(r.growth))
                   for rank, r in enumerate(ranked.itertuples(), start=1)]
        players += [_player(r, None, False, "none") for r in lost.sort_values("name").itertuples()]
        seasons.append({"season": season_label(season), "cutoff": f"{season}-{CUTOFF}",
                        "check_date": f"{season + HORIZON}-{CUTOFF}", "top": len(picked), "players": players})
    return seasons


def _player(r, rank: int | None, picked: bool, result: str) -> dict:
    return {"rank": rank, "tm_id": int(r.player_id), "name": r.name, "club": r.club, "league": r.league,
            "pos": r.pos, "age": int(r.age), "price": float(r.price_now), "picked": picked, "outcome": result}
