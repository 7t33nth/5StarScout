"""Настоящие прогнозы: списки кандидатов на рост оценки по сезонам 2024/25 и 2025/26.

Модель, признаки и правила отбора те же, что на экзамене (протокол, §2–4). Отличие одно:
будущей оценки у этих игроков ещё нет.
"""
import numpy as np
import pandas as pd
from sklearn.pipeline import Pipeline

from ..analytics.bridge import read_pitchapi
from ..config import CUTOFF, HORIZON, MAX_AGE, MIN_MINUTES, PRICE_MAX, PRICE_MIN, RAW
from ..data.fbref_s6 import S6_FILE, read_raw, to_club_rows
from ..data.matching import normalize_name
from ..data.pitchapi_season import club_rows, match_to_transfermarkt
from ..data.prices import attach_prices
from ..data.sources import PROFILES, load_sources
from ..dataset import load_all_prices, seasons_from_rows
from ..features.build import add_features, feature_sets
from ..models import ridge

LIVE_SEASON = 2026  # 2025/26, статистика из PitchAPI
SEASON_START = "08-01"  # на эту дату считаем возраст, как в FBref


def decision_date(season: int) -> pd.Timestamp:
    return pd.Timestamp(f"{season}-{CUTOFF}")


def candidates(df: pd.DataFrame, season: int) -> pd.DataFrame:
    """Кто проходит отбор в список сезона."""
    return df[(df.season == season) & (df.age <= MAX_AGE) & (df.minutes >= MIN_MINUTES)
              & df.price_now.between(PRICE_MIN, PRICE_MAX)]


def fit(df: pd.DataFrame, season: int) -> tuple[Pipeline, list[str], pd.DataFrame]:
    """Модель для списка сезона. Обучение только на целях, известных строго до даты решения."""
    columns = list(feature_sets(df).values())[-1]
    fut, fut_date = f"price_{HORIZON}y", f"date_{HORIZON}y"
    train = df[df[fut].notna() & df.price_now.notna() & (df.age <= MAX_AGE) & (df.minutes >= 600)
               & df.price_now.between(3e5, 2e7) & (df.season + HORIZON <= season)
               & (df[fut_date] < decision_date(season))]
    assert train[fut_date].max() < decision_date(season) and train.season.max() < season, "Утечка из будущего"
    target = np.log(train[fut] / train.price_now)
    model = ridge().fit(train[columns], target - target.groupby(train.season).transform("median"))
    return model, columns, train


def predict(df: pd.DataFrame, season: int) -> pd.DataFrame:
    """Список кандидатов сезона."""
    model, columns, _ = fit(df, season)
    test = candidates(df, season)
    assert (test.date_now <= decision_date(season)).all(), "Оценка позже даты решения"
    out = test.assign(score=model.predict(test[columns])).sort_values("score", ascending=False)
    return out.assign(rank=range(1, len(out) + 1)).reset_index(drop=True)


def live_rows(history: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Строки игрок × клуб сезона 2025/26 и список тех, кого не нашли на Transfermarkt."""
    _, s2 = load_sources(RAW)
    profiles = pd.read_csv(s2 / PROFILES, usecols=["player_id", "player_name", "date_of_birth"])
    values = pd.read_csv(RAW / "player_valuations.csv",
                         usecols=["player_id", "date", "current_club_id", "player_club_domestic_competition_id"])
    values = values.rename(columns={"current_club_id": "club_id", "player_club_domestic_competition_id": "comp"})
    recent = values[values.date.between(f"{LIVE_SEASON - 1}-07-01", f"{LIVE_SEASON}-{CUTOFF}")]
    rows = club_rows(read_pitchapi())
    pairs = match_to_transfermarkt(rows, profiles, recent, history[["name", "player_id"]].drop_duplicates())
    rows = rows.merge(pairs, on="pitch_id", how="left", validate="many_to_one")
    born = pd.to_datetime(profiles.date_of_birth, errors="coerce")
    born.index = profiles.player_id
    birth = rows.player_id.map(born[~born.index.duplicated()])
    age = (pd.Timestamp(f"{LIVE_SEASON - 1}-{SEASON_START}") - birth).dt.days // 365.25
    # у кого нет профиля S2, возраст продолжаем от последнего сезона S6
    last = history.sort_values("season").drop_duplicates("player_id", keep="last")
    from_s6 = rows.player_id.map(dict(zip(last.player_id, last.age + LIVE_SEASON - last.season, strict=True)))
    age = age.fillna(from_s6)
    rows = rows.assign(Season_End_Year=LIVE_SEASON, born=LIVE_SEASON - 1 - age, age=age,
                       name_key=rows.Player.map(normalize_name).where(rows.player_id.notna(), rows.pitch_id))
    missing = rows[rows.player_id.isna()].groupby("pitch_id").agg(
        name=("Player", "first"), club=("Squad", "first"), minutes=("Min_Playing", "sum"))
    return rows, missing.sort_values("minutes", ascending=False).reset_index(drop=True)


def with_live_season(history: pd.DataFrame, root=RAW) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Добавляет сезон 2025/26 к таблице S6 и пересчитывает признаки."""
    _, s2 = load_sources(root)
    rows, missing = live_rows(history)
    live = seasons_from_rows(rows)
    live = live[live.player_id.notna()].astype({"player_id": "int64"})
    live = attach_prices(live, load_all_prices(root, s2))
    both = pd.concat([history, live], ignore_index=True)
    derived = ["log_price", "price_growth", "no_prev_price", "club_price"]
    both = both.drop(columns=[c for c in both if c.startswith(("z_", "pos_", "league_")) or c in derived])
    return add_features(both), missing


def s6_missing(history: pd.DataFrame, season: int) -> int:
    """Сколько игроков сезона S6 с 900+ минутами не нашлось на Transfermarkt."""
    rows = to_club_rows(read_raw(RAW / S6_FILE))
    rows = rows[(rows.Season_End_Year == season) & ~rows.Pos.str.startswith("GK", na=False)]
    total = rows.groupby(["Player", "born"]).Min_Playing.sum()
    found = history[(history.season == season) & (history.minutes >= MIN_MINUTES)]
    return max(int((total >= MIN_MINUTES).sum()) - len(found), 0)
