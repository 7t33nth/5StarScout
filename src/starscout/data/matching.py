"""Кто из игроков S6 какой игрок на Transfermarkt.

Порядок: таблица S3, затем имя + год рождения по профилям S2, остальное — на ручную проверку.
"""
import re
from pathlib import Path

import pandas as pd
from unidecode import unidecode

KEY = ["name_key", "born"]


def normalize_name(name: str) -> str:
    """Без акцентов, регистра и знаков: «Ødegaard, M.» -> «odegaard m»."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", unidecode(str(name)).lower()).split())


def unique_pairs(df: pd.DataFrame, value: str) -> pd.DataFrame:
    """Оставляет только те «имя + год рождения», за которыми стоит ровно один игрок."""
    pairs = df.dropna(subset=KEY + [value]).drop_duplicates(KEY + [value])
    return pairs.drop_duplicates(KEY, keep=False)[KEY + [value]]


def from_mapping(s1_players: pd.DataFrame, mapping: pd.DataFrame) -> pd.DataFrame:
    """s1_players: Player, Born, Url из S1. mapping: fbref_id, player_id из S3."""
    s1 = pd.DataFrame({"name_key": s1_players.Player.map(normalize_name), "born": s1_players.Born,
                       "fbref_id": s1_players.Url.str.extract(r"players/([0-9a-f]{8})")[0]})
    ids = unique_pairs(s1, "fbref_id").merge(mapping, on="fbref_id")
    return ids[KEY + ["player_id"]].assign(method="mapping")


def drop_wrong_birth_year(table: pd.DataFrame, profiles: pd.DataFrame) -> pd.DataFrame:
    """Убирает пары, где год рождения в профиле Transfermarkt другой: в таблице S3 есть ошибки.

    Расхождение в 1 год допускается, пустая дата рождения не считается ошибкой.
    """
    born = pd.to_datetime(profiles.date_of_birth, errors="coerce").dt.year
    known = table.player_id.map(dict(zip(profiles.player_id, born, strict=True)))
    return table[known.isna() | ((known - table.born).abs() <= 1)]


def from_profiles(profiles: pd.DataFrame) -> pd.DataFrame:
    """profiles: player_id, player_name, date_of_birth из S2."""
    names = profiles.player_name.str.replace(r"\s*\(\d+\)$", "", regex=True)  # «Miroslav Klose (10)»
    p = pd.DataFrame({"name_key": names.map(normalize_name), "player_id": profiles.player_id,
                      "born": pd.to_datetime(profiles.date_of_birth, errors="coerce").dt.year})
    return unique_pairs(p, "player_id").assign(method="name_birth")


def read_manual(path: Path) -> pd.DataFrame:
    """Ручные соответствия: колонки player, born, player_id. Файла может не быть."""
    if not path.exists():
        return pd.DataFrame(columns=KEY + ["player_id", "method"])
    m = pd.read_csv(path)
    return pd.DataFrame({"name_key": m.player.map(normalize_name), "born": m.born,
                         "player_id": m.player_id, "method": "manual"})


def match_players(rows: pd.DataFrame, sources: list[pd.DataFrame]) -> pd.DataFrame:
    """Добавляет к строкам S6 колонки name_key, player_id и method. Первый источник главнее."""
    filled = [s for s in sources if len(s)]
    table = pd.concat(filled).astype({"born": float}).drop_duplicates(KEY, keep="first")
    out = rows.assign(name_key=rows.Player.map(normalize_name), born=rows.born.astype(float))
    return out.merge(table, on=KEY, how="left", validate="many_to_one")


def unmatched(rows: pd.DataFrame) -> pd.DataFrame:
    """Список на ручную проверку: кого не нашли, сначала те, кто больше играл."""
    left = rows[rows.player_id.isna()]
    table = left.groupby(["Player", "born"], dropna=False).agg(
        minutes=("Min_Playing", "sum"), club=("Squad", "last"), last_season=("Season_End_Year", "max"))
    return table.reset_index().sort_values("minutes", ascending=False)
