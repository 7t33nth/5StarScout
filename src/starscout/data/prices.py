"""Оценки Transfermarkt на даты решения."""
from pathlib import Path

import pandas as pd

from ..config import CUTOFF, EXAM_SEASONS, MAX_PRICE_AGE
from ..guard import protocol_frozen
from .sources import MAPPING, PRICES

# Выгрузка может обрываться чуть раньше 15 июля: S4 заканчивается 12.06.2026
FUTURE_MARGIN = 45  # дней

# Название колонки -> сдвиг в годах относительно даты решения
SHIFTS = {"prev": -1, "now": 0, "1y": 1, "2y": 2, "3y": 3}


def read_mapping(s1: Path) -> pd.DataFrame:
    """Таблица S3: fbref_id -> player_id на Transfermarkt."""
    m = pd.read_csv(s1 / MAPPING, encoding="latin1")
    m["fbref_id"] = m.UrlFBref.str.extract(r"players/([0-9a-f]{8})")[0]
    m["player_id"] = pd.to_numeric(m.UrlTmarkt.str.extract(r"spieler/(\d+)")[0])
    return m.dropna(subset=["fbref_id", "player_id"]).drop_duplicates("fbref_id")[["fbref_id", "player_id"]]


def read_prices(s2: Path) -> pd.DataFrame:
    """История оценок S2 без нулевых цен, по возрастанию даты."""
    p = pd.read_csv(s2 / PRICES)
    p["price_date"] = pd.to_datetime(p.date_unix).astype("datetime64[ns]")
    return p[p.value > 0].sort_values("price_date")[["player_id", "price_date", "value"]]


def price_at(df: pd.DataFrame, prices: pd.DataFrame, shift: int) -> pd.DataFrame:
    """Последняя оценка не позже 15 июля года (сезон + shift) и не старше 400 дней."""
    cutoff = pd.to_datetime((df.season + shift).astype(str) + "-" + CUTOFF).astype("datetime64[ns]")
    query = pd.DataFrame({"player_id": df.player_id, "row": df.index, "cutoff": cutoff}).sort_values("cutoff")
    found = pd.merge_asof(query, prices, left_on="cutoff", right_on="price_date", by="player_id",
                          tolerance=pd.Timedelta(days=MAX_PRICE_AGE))
    return found.set_index("row")


def attach_prices(df: pd.DataFrame, prices: pd.DataFrame, unlocked: bool | None = None) -> pd.DataFrame:
    """Добавляет колонки price_* и date_*. Нужны колонки season и player_id.

    Пока экзамен закрыт, будущие цены игроков сезонов 2022/23 и 2023/24 остаются пустыми.
    """
    unlocked = protocol_frozen() if unlocked is None else unlocked
    df = df.reset_index(drop=True).copy()
    prices = prices.sort_values("price_date")  # этого требует merge_asof
    # Если даты решения ещё не было в данных, цена «из будущего» неизвестна
    last_known = prices.price_date.max() + pd.Timedelta(days=FUTURE_MARGIN)
    locked = df.season.isin(EXAM_SEASONS) & (not unlocked)
    for name, shift in SHIFTS.items():
        found = price_at(df, prices, shift)
        df[f"price_{name}"], df[f"date_{name}"] = found.value, found.price_date
        if shift > 0:  # цена из будущего относительно даты решения
            cutoff = pd.to_datetime((df.season + shift).astype(str) + "-" + CUTOFF)
            df.loc[locked | (cutoff > last_known), [f"price_{name}", f"date_{name}"]] = None
    return df


def add_prices(df: pd.DataFrame, s1: Path, s2: Path) -> pd.DataFrame:
    df = df.merge(read_mapping(s1), on="fbref_id", how="left", validate="many_to_one")
    df = df[df.player_id.notna()].copy()
    df["player_id"] = df.player_id.astype("int64")
    return attach_prices(df, read_prices(s2))
