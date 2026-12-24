"""Статистика S6 (топ-5 лиг, 2017/18–2024/25).

В файле разделитель «;» и десятичная запятая. Идентификатора игрока нет, только имя и год рождения.
"""
from pathlib import Path

import pandas as pd

S6_FILE = "Top5_League_Players_2017to2024_dataset.csv"
ROW_KEY = ["season", "league", "team", "player", "born_"]  # одна строка на игрока и клуб за сезон
# Наша колонка -> колонка S6
COLUMNS = {
    "goals": "Performance_Gls", "assists": "Performance_Ast", "npxg": "Expected_npxG", "xag": "Expected_xAG",
    "touches": "Touches_Touches", "prog_carries": "Carries_PrgC", "take_ons_won": "Take-Ons_Succ",
    "prog_passes": "PrgP_", "key_passes": "KP_", "sca": "SCA_SCA", "tackles": "Tackles_Tkl",
    "interceptions": "Int_", "blocks": "Blocks_Blocks", "clearances": "Clr_",
    "aerials_won": "Aerial Duels_Won", "recoveries": "Performance_Recov",
}


def read_raw(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, sep=";", decimal=",", low_memory=False)


def drop_duplicate_rows(df: pd.DataFrame) -> pd.DataFrame:
    """Убирает повторы игрока в клубе (511 копий Torrasi в 2017/18). Остаётся самая заполненная строка."""
    missing = df[list(COLUMNS.values())].isna().sum(axis=1)
    order = missing.sort_values(kind="stable").index
    return df.loc[order].drop_duplicates(ROW_KEY).sort_index()


def season_end_year(code: pd.Series) -> pd.Series:
    """1718 -> 2018."""
    return 2000 + code.astype(int) % 100


def to_club_rows(raw: pd.DataFrame) -> pd.DataFrame:
    """Переводит таблицу S6 в те же названия колонок, что у строк из S1."""
    df = drop_duplicate_rows(raw)
    out = pd.DataFrame({
        "Season_End_Year": season_end_year(df.season),
        "Player": df.player, "born": df.born_, "Squad": df.team,
        "Comp": df.league.str.split("-", n=1).str[1],  # «ENG-Premier League» -> «Premier League»
        "Pos": df.pos_, "age": df.age_,
        "Min_Playing": df["Playing Time_Min"], "Starts_Playing": df["Playing Time_Starts"],
    })
    for name, column in COLUMNS.items():
        out[name] = df[column]
    return out[out.Min_Playing > 0].reset_index(drop=True)
