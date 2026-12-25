"""Статистические аналоги игрока.

Два разных вопроса:
- «style»: кто играет похоже (косинус между векторами z-оценок, масштаб не важен);
- «scale»: у кого похожий объём и уровень (евклидово расстояние между теми же векторами).
"""
import numpy as np
import pandas as pd

from ..config import METRICS, MIN_MINUTES

Z_COLUMNS = [f"z_{c}" for c in METRICS]


def cosine_similarity(matrix: np.ndarray, vector: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1) * np.linalg.norm(vector)
    return np.divide(matrix @ vector, norms, out=np.zeros(len(matrix)), where=norms > 0)


def similar_players(df: pd.DataFrame, player_id: int, season: int, kind: str = "style", n: int = 5,
                    min_minutes: int = MIN_MINUTES) -> pd.DataFrame:
    """Ближайшие игроки той же позиции среди сезонов не позже выбранного (будущее не видно)."""
    target = df[(df.player_id == player_id) & (df.season == season)]
    if len(target) != 1:
        raise ValueError(f"Нет игрока {player_id} в сезоне {season}")
    pool = df[(df.pos == target.pos.iloc[0]) & (df.season <= season) & (df.minutes >= min_minutes)
              & df.player_id.notna() & (df.player_id != player_id)]
    matrix = pool[Z_COLUMNS].fillna(0).to_numpy()
    vector = target[Z_COLUMNS].fillna(0).to_numpy()[0]
    if kind == "style":
        score, ascending = cosine_similarity(matrix, vector), False
    elif kind == "scale":
        score, ascending = np.linalg.norm(matrix - vector, axis=1), True
    else:
        raise ValueError(f"Неизвестный вид сходства: {kind}")
    ranked = pool.assign(score=score).sort_values("score", ascending=ascending)
    # один игрок — одна строка: берём его самый похожий сезон
    out = ranked.drop_duplicates("player_id").head(n)[["player_id", "name", "season", "club", "score"]]
    return out.astype({"player_id": "int64"})
