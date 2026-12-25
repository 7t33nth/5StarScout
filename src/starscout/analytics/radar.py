"""Радар игрока: процентили среди игроков той же позиции и того же сезона."""
import pandas as pd
from matplotlib.figure import Figure
from mplsoccer import PyPizza

from ..config import MIN_MINUTES

# Колонка таблицы -> подпись на радаре
AXES = {
    "goals": "Голы", "npxg": "npxG", "assists": "Ассисты", "xag": "xAG", "key_passes": "Ключевые\nпасы",
    "sca": "Действия\nдо удара", "prog_passes": "Прогресс.\nпасы", "prog_carries": "Прогресс.\nведения",
    "take_ons_won": "Обводки", "touches": "Касания", "tackles": "Отборы", "int_blocks": "Перехваты\nи блоки",
    "recoveries": "Возвраты", "aerials_won": "Верховые",
}


def percentiles(df: pd.DataFrame, player_id: int, season: int, min_minutes: int = MIN_MINUTES) -> pd.Series:
    """Доля игроков сравнения (в процентах), которых игрок превосходит по каждой метрике.

    Сравниваем с той же позицией. Если в таблице есть роль (service/roles.py) и у игрока она
    известна, то только с игроками той же роли.
    """
    target = df[(df.player_id == player_id) & (df.season == season)]
    if len(target) != 1:
        raise ValueError(f"Нет игрока {player_id} в сезоне {season}")
    peers = df[(df.season == season) & (df.pos == target.pos.iloc[0]) & (df.minutes >= min_minutes)]
    if "role" in df and pd.notna(target.role.iloc[0]):
        peers = peers[peers.role == target.role.iloc[0]]
    return pd.Series({c: round(100 * (peers[c] < target[c].iloc[0]).mean()) for c in AXES})


def radar(df: pd.DataFrame, player_id: int, season: int) -> Figure:
    values = percentiles(df, player_id, season)
    row = df[(df.player_id == player_id) & (df.season == season)].iloc[0]
    pizza = PyPizza(params=list(AXES.values()), background_color="#fcfcfb", straight_line_color="#d9d8d3",
                    last_circle_color="#d9d8d3", other_circle_color="#e8e7e2")
    fig, _ = pizza.make_pizza(values.tolist(), figsize=(7, 7.5),
                              kwargs_slices={"facecolor": "#2a78d6", "edgecolor": "#fcfcfb", "linewidth": 2},
                              kwargs_params={"color": "#0b0b0b", "fontsize": 9},
                              kwargs_values={"color": "#0b0b0b", "fontsize": 9,
                                             "bbox": {"facecolor": "#fcfcfb", "edgecolor": "#2a78d6",
                                                      "boxstyle": "round"}})
    fig.text(0.5, 0.98, f"{row['name']}, {row.club}, {season - 1}/{season % 100:02d}", ha="center", fontsize=13)
    fig.text(0.5, 0.95, f"Процентили среди игроков позиции {row.pos} от {MIN_MINUTES} минут", ha="center",
             fontsize=9, color="#52514e")
    return fig
