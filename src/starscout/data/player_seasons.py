"""Таблица «игрок × сезон» из статистики FBref."""
from pathlib import Path

import pandas as pd
import pyreadr

from ..config import SEASONS
from .sources import S1_STATS

KEY = ["Season_End_Year", "Squad", "Url"]
# Наше имя метрики -> (таблица FBref, колонка). Счётчики складываются и переводятся в «на 90 минут».
COUNTS = {
    "goals": ("standard", "Gls"), "assists": ("standard", "Ast"),
    "npxg": ("standard", "npxG_Expected"), "xag": ("standard", "xAG_Expected"),
    "touches": ("possession", "Touches_Touches"), "prog_carries": ("possession", "Prog_Carries"),
    "take_ons_won": ("possession", "Succ_Dribbles"),
    "prog_passes": ("passing", "Prog"), "key_passes": ("passing", "KP"), "sca": ("gca", "SCA_SCA"),
    "tackles": ("defense", "Tkl_Tackles"), "interceptions": ("defense", "Int"),
    "blocks": ("defense", "Blocks_Blocks"), "clearances": ("defense", "Clr"),
    "aerials_won": ("misc", "Won_Aerial"), "recoveries": ("misc", "Recov"),
}


def read_table(s1: Path, name: str) -> pd.DataFrame:
    return pyreadr.read_r(str(s1 / S1_STATS / f"big5_{name}.rds"))[None]


def read_club_rows(s1: Path) -> pd.DataFrame:
    """Одна строка на игрока, сезон и клуб, со всеми нужными счётчиками."""
    base = read_table(s1, "player_standard")
    columns = KEY + ["Player", "Pos", "Age", "Comp", "Min_Playing", "Starts_Playing"]
    df = base[base.Season_End_Year.isin(SEASONS)][columns].copy()
    assert not df.duplicated(KEY).any(), "Дубли игрок-сезон-клуб"
    for table in {table for table, _ in COUNTS.values()}:
        rename = {column: name for name, (t, column) in COUNTS.items() if t == table}
        part = read_table(s1, f"player_{table}")[KEY + list(rename)].rename(columns=rename).drop_duplicates(KEY)
        df = df.merge(part, on=KEY, how="left", validate="one_to_one")
    return df


def add_touch_share(df: pd.DataFrame) -> pd.DataFrame:
    """Замена владению: касания команды за матч относительно среднего по лиге (корреляция 0,97)."""
    team = df.groupby(["Season_End_Year", "Comp", "Squad"])[["touches", "Min_Playing"]].sum()
    per_match = team.touches / (team.Min_Playing / 990)  # 990 = 11 игроков по 90 минут
    share = (per_match / per_match.groupby(level=[0, 1]).transform("mean")).rename("touch_share")
    return df.join(share, on=["Season_End_Year", "Comp", "Squad"])


def merge_clubs(df: pd.DataFrame, id_column: str = "fbref_id") -> pd.DataFrame:
    """Несколько клубов за сезон сводим в одну строку.

    Счётчики складываем, долю касаний взвешиваем по минутам,
    клуб, лигу и позицию берём там, где сыграно больше минут.
    """
    df = df.assign(share_x_min=df.touch_share * df.Min_Playing).sort_values("Min_Playing", ascending=False)
    out = df.groupby(["Season_End_Year", id_column]).agg(
        name=("Player", "first"), pos=("Pos", "first"), club=("Squad", "first"), league=("Comp", "first"),
        clubs=("Squad", "nunique"), age=("age", "first"), minutes=("Min_Playing", "sum"),
        starts=("Starts_Playing", "sum"), share_x_min=("share_x_min", "sum"),
        **{c: (c, "sum") for c in COUNTS}).reset_index()
    out = out.rename(columns={"Season_End_Year": "season"})
    out["season"] = out.season.astype(int)
    out["touch_share"] = out.share_x_min / out.minutes
    return out.drop(columns="share_x_min")


def build_player_seasons(s1: Path) -> pd.DataFrame:
    df = add_touch_share(read_club_rows(s1))
    df["fbref_id"] = df.Url.str.extract(r"players/([0-9a-f]{8})")[0]
    df = df[df.fbref_id.notna() & (df.Min_Playing > 0)]
    df["age"] = pd.to_numeric(df.Age.astype(str).str[:2], errors="coerce")
    return to_per_90(merge_clubs(df))


def to_per_90(df: pd.DataFrame) -> pd.DataFrame:
    """Оставляет полевых игроков и переводит счётчики в «на 90 минут»."""
    out = df.copy()
    out["pos"] = out.pos.str[:2]
    out = out[out.pos.isin(["DF", "MF", "FW"])]  # без вратарей и строк без позиции
    for c in COUNTS:
        out[c] = out[c] / out.minutes * 90
    out["int_blocks"] = out.interceptions + out.blocks
    return out
