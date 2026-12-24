"""Признаки модели v1."""
import numpy as np
import pandas as pd

from ..config import ADVANCED, BASIC, METRICS


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["log_price"] = np.log(df.price_now)
    df["price_growth"] = np.log(df.price_now / df.price_prev).fillna(0)
    df["no_prev_price"] = df.price_prev.isna().astype(float)
    club = df.groupby(["season", "club"]).price_now.median().rename("club_price")
    df["club_price"] = np.log(df.join(club, on=["season", "club"]).club_price)
    # z-оценка внутри позиции и ТОГО ЖЕ сезона: данные других сезонов не используются
    regular = df[df.minutes >= 600].groupby(["season", "pos"])[METRICS]
    mean, std = regular.mean(), regular.std()
    idx = pd.MultiIndex.from_frame(df[["season", "pos"]])
    for c in METRICS:
        df[f"z_{c}"] = ((df[c].values - mean[c].reindex(idx).values) / std[c].reindex(idx).values).clip(-3, 3)
    dummies = pd.get_dummies(df[["pos", "league"]], dtype=float)
    return pd.concat([df, dummies], axis=1)


def feature_sets(df: pd.DataFrame) -> dict[str, list[str]]:
    """Четыре модели из протокола, §4: каждая следующая добавляет признаки."""
    who = ["age"] + [c for c in df if c.startswith(("pos_", "league_"))]
    price = who + ["log_price"]
    trend = price + ["price_growth", "no_prev_price"]
    basic = trend + ["minutes", "starts"] + [f"z_{c}" for c in BASIC]
    full = basic + [f"z_{c}" for c in ADVANCED] + ["touch_share", "club_price"]
    return {"возраст+лига+цена": price, "главный бейзлайн (+рост цены)": trend,
            "+ минуты, голы, ассисты": basic, "полная модель v1": full}
