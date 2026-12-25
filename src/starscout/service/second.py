"""Вторые дивизионы за 2025/26: отдельный список «эксперимент» (план, этап 4).

Модель v1 и правила отбора те же, что у основных списков, обучение только на топ-5 лигах.
На вторых дивизионах модель не училась и не проверялась, поэтому точность не заявляется.
Процентили и z-оценки считаются внутри вторых дивизионов, а не вместе с топ-5.
"""
import json
from pathlib import Path

import pandas as pd

from ..analytics.bridge import read_pitchapi
from ..config import CUTOFF, MIN_MINUTES, RAW
from ..data.pitchapi import OUT, SECOND
from ..data.pitchapi_season import SECOND_LEAGUES, club_rows, match_to_transfermarkt
from ..data.prices import attach_prices
from ..data.sources import PROFILES, load_sources
from ..dataset import load_all_prices, seasons_from_rows
from ..features.build import add_features
from .forecast import LIVE_SEASON, SEASON_START, predict


def read_second(folder: Path = OUT) -> pd.DataFrame:
    matches = read_pitchapi(folder, tuple(SECOND))
    # в нескольких десятках строк нет данных о составе: минуты берём из статистики матча, не больше 90
    return matches.assign(minutes_basic=matches.minutes_basic.fillna(matches.minutes.clip(upper=90)),
                          started=matches.started.eq(True))


def identity_tables(profiles: pd.DataFrame, values: pd.DataFrame) -> pd.DataFrame:
    """Клубы игроков для сопоставления: из выгрузки оценок за сезон и из профилей S2.

    В выгрузке оценок есть в основном клубы высших лиг, поэтому без профилей
    большинство игроков вторых дивизионов не найти. Клубы нужны только чтобы
    отличить однофамильцев, в признаки модели они не идут.
    """
    window = values.date.between(f"{LIVE_SEASON - 1}-06-01", f"{LIVE_SEASON}-{CUTOFF}")
    from_values = values[window].rename(columns={"current_club_id": "club_id"})[["player_id", "club_id"]]
    from_profiles = profiles[profiles.player_id.isin(from_values.player_id) | profiles.current_club_id.notna()]
    from_profiles = from_profiles.rename(columns={"current_club_id": "club_id"})[["player_id", "club_id"]]
    out = pd.concat([from_values, from_profiles.dropna()], ignore_index=True)
    return out.astype({"club_id": "int64"}).drop_duplicates().assign(comp=None)


def second_table(history: pd.DataFrame, root: Path = RAW) -> tuple[pd.DataFrame, dict]:
    """Таблица «игрок × сезон» вторых дивизионов и соответствие «игрок PitchAPI -> Transfermarkt».

    У ненайденных игроков player_id пустой.
    """
    _, s2 = load_sources(root)
    profiles = pd.read_csv(s2 / PROFILES, usecols=["player_id", "player_name", "date_of_birth", "current_club_id"])
    values = pd.read_csv(root / "player_valuations.csv", usecols=["player_id", "date", "current_club_id"])
    prices = load_all_prices(root, s2)
    # только игроки, у которых есть оценка не старше 400 дней: так меньше ложных однофамильцев
    cutoff = pd.Timestamp(f"{LIVE_SEASON}-{CUTOFF}")
    alive = prices[prices.price_date.between(cutoff - pd.Timedelta(days=400), cutoff)].player_id.unique()
    rows = club_rows(read_second(), SECOND_LEAGUES)
    pairs = match_to_transfermarkt(rows, profiles[profiles.player_id.isin(alive)],
                                   identity_tables(profiles[profiles.player_id.isin(alive)],
                                                   values[values.player_id.isin(alive)]),
                                   history.loc[history.player_id.isin(alive), ["name", "player_id"]].drop_duplicates(),
                                   comps=None)
    rows = rows.merge(pairs, on="pitch_id", how="left", validate="many_to_one")
    born = pd.to_datetime(profiles.date_of_birth, errors="coerce")
    born.index = profiles.player_id
    age = (pd.Timestamp(f"{LIVE_SEASON - 1}-{SEASON_START}")
           - rows.player_id.map(born[~born.index.duplicated()])).dt.days // 365.25
    last = history.sort_values("season").drop_duplicates("player_id", keep="last")
    age = age.fillna(rows.player_id.map(dict(zip(last.player_id, last.age + LIVE_SEASON - last.season,
                                                  strict=True))))
    born = (LIVE_SEASON - 1 - age).fillna(0)  # пустой год рождения выкинул бы ненайденных из таблицы
    rows = rows.assign(Season_End_Year=LIVE_SEASON, born=born, age=age, name_key=rows.pitch_id)
    seasons = seasons_from_rows(rows)
    found = seasons[seasons.player_id.notna()].astype({"player_id": "int64"})
    lost = seasons[seasons.player_id.isna()]
    table = pd.concat([attach_prices(found, prices), lost], ignore_index=True)
    matched = rows.dropna(subset=["player_id"]).drop_duplicates("pitch_id")
    return add_features(table), dict(zip(matched.pitch_id, matched.player_id.astype("int64"), strict=True))


def predict_second(history: pd.DataFrame, second: pd.DataFrame, exclude: set[int]) -> pd.DataFrame:
    """Список кандидатов вторых дивизионов. exclude — кто уже есть в основном списке сезона.

    Обучение то же, что у основного списка: только прошлые сезоны топ-5. Колонки лиг
    у игроков вторых дивизионов нулевые: это сдвигает всех одинаково и порядок не меняет.

    Берём только оценки, выставленные уже по ходу сезона (с 1 августа 2025). Во вторых
    дивизионах много оценок годовой давности: с ними весь рост за сыгранный сезон
    попал бы в «прогноз».
    """
    rows = second[second.player_id.notna() & (second.date_now >= pd.Timestamp(f"{LIVE_SEASON - 1}-{SEASON_START}"))]
    rows = rows.drop(columns=[c for c in rows if c.startswith("league_")])
    both = pd.concat([history[history.season < LIVE_SEASON], rows], ignore_index=True)
    dummies = [c for c in both if c.startswith(("pos_", "league_"))]
    both[dummies] = both[dummies].fillna(0)
    ranked = predict(both, LIVE_SEASON)
    ranked = ranked[~ranked.player_id.isin(exclude)].astype({"player_id": "int64"})
    return ranked.assign(rank=range(1, len(ranked) + 1)).reset_index(drop=True)


def not_found(second: pd.DataFrame) -> int:
    """Сколько полевых игроков с 900+ минутами не нашлось на Transfermarkt."""
    return int((second.player_id.isna() & (second.minutes >= MIN_MINUTES)).sum())


def in_main_list(path: Path) -> set[int]:
    return {p["tm_id"] for p in json.loads(path.read_text(encoding="utf-8"))["players"]}
