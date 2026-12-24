"""Сборка таблиц «игрок × сезон» для модели.

build()      — S1 + S2: эталон пробного прогона, только сезоны разработки.
build_full() — S6 + S2 + S4: все сезоны с 2017/18 по 2024/25.
"""
from pathlib import Path

import pandas as pd

from .config import RAW, ROOT
from .data.fbref_s6 import S6_FILE, read_raw, to_club_rows
from .data.matching import (
    drop_wrong_birth_year,
    from_mapping,
    from_profiles,
    match_players,
    read_manual,
    unmatched,
)
from .data.player_seasons import add_touch_share, build_player_seasons, merge_clubs, read_table, to_per_90
from .data.prices import add_prices, attach_prices, read_mapping, read_prices
from .data.sources import PROFILES, load_sources
from .data.valuations import combine_prices, read_valuations
from .features.build import add_features

MANUAL_MATCHES = ROOT / "data" / "manual_matches.csv"


def build(root: Path = RAW) -> pd.DataFrame:
    s1, s2 = load_sources(root)
    return add_features(add_prices(build_player_seasons(s1), s1, s2))


def matched_s6_rows(root: Path, s1: Path, s2: Path) -> pd.DataFrame:
    """Строки S6 (игрок × клуб × сезон) с найденными игроками Transfermarkt."""
    rows = to_club_rows(read_raw(root / S6_FILE))
    profiles = pd.read_csv(s2 / PROFILES, usecols=["player_id", "player_name", "date_of_birth"])
    mapped = from_mapping(read_table(s1, "player_standard"), read_mapping(s1))
    sources = [read_manual(MANUAL_MATCHES), drop_wrong_birth_year(mapped, profiles),
               from_profiles(profiles)]
    return match_players(rows, sources)


def seasons_from_rows(rows: pd.DataFrame) -> pd.DataFrame:
    """Сводит клубы за сезон. Ненайденные игроки остаются под именем и годом рождения."""
    rows = add_touch_share(rows)
    fallback = rows.name_key + "|" + rows.born.astype(str)
    rows = rows.assign(uid=rows.player_id.astype("Int64").astype(str).where(rows.player_id.notna(), fallback))
    extra = rows.drop_duplicates(["Season_End_Year", "uid"])[["Season_End_Year", "uid", "player_id", "method"]]
    out = to_per_90(merge_clubs(rows, "uid"))
    return out.merge(extra.rename(columns={"Season_End_Year": "season"}), on=["season", "uid"], how="left",
                     validate="one_to_one")


def load_all_prices(root: Path, s2: Path) -> pd.DataFrame:
    return combine_prices(read_prices(s2), read_valuations(root / "player_valuations.csv"))


def build_full(root: Path = RAW) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Возвращает таблицу для модели и список ненайденных игроков."""
    s1, s2 = load_sources(root)
    rows = matched_s6_rows(root, s1, s2)
    seasons = seasons_from_rows(rows)
    found = seasons[seasons.player_id.notna()].astype({"player_id": "int64"})
    priced = attach_prices(found, load_all_prices(root, s2))
    return add_features(priced), unmatched(rows)
