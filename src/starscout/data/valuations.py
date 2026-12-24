"""Цены S4 (Kaggle player-scores): продолжают S2 после 11.09.2025."""
from pathlib import Path

import pandas as pd

# Одна и та же оценка в S4 датирована днём позже, чем в S2 (похоже на разницу часовых поясов).
# После сдвига на день значения совпадают в 99,99% из 284 тысяч общих точек.
S4_DATE_SHIFT = pd.Timedelta(days=1)


def read_valuations(path: Path) -> pd.DataFrame:
    """Приводит S4 к тем же колонкам, что и S2: player_id, price_date, value."""
    v = pd.read_csv(path, usecols=["player_id", "date", "market_value_in_eur"])
    v["price_date"] = (pd.to_datetime(v.date) - S4_DATE_SHIFT).astype("datetime64[ns]")
    v = v.rename(columns={"market_value_in_eur": "value"})
    return v[v.value > 0][["player_id", "price_date", "value"]]


def compare_on_common_dates(s2: pd.DataFrame, s4: pd.DataFrame) -> dict:
    """Сверка источников перед объединением: совпадают ли оценки на общих датах."""
    both = s2.merge(s4, on=["player_id", "price_date"], suffixes=("_s2", "_s4"))
    equal = (both.value_s2 == both.value_s4).mean() if len(both) else float("nan")
    return {"common": len(both), "equal_share": float(equal)}


def combine_prices(s2: pd.DataFrame, s4: pd.DataFrame) -> pd.DataFrame:
    """S2 как есть, из S4 только оценки после последней даты S2."""
    newer = s4[s4.price_date > s2.price_date.max()]
    return pd.concat([s2, newer], ignore_index=True).sort_values("price_date")
