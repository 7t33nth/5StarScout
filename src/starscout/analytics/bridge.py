"""Мост S6 2024/25 → PitchAPI 2025/26 (DATA.md, §5).

Общего сезона у источников нет, поэтому смотрим, повторяется ли метрика год к году так же хорошо,
как внутри FBref. Если заметно хуже, значит источники считают её по-разному.
"""
from pathlib import Path

import pandas as pd

from ..config import ADVANCED, MIN_MINUTES, RAW
from ..data.fbref_s6 import S6_FILE, read_raw, to_club_rows
from ..data.matching import normalize_name
from ..data.pitchapi import OUT, TOP5

# Повторяемость внутри FBref у игроков с 900+ минутами, из DATA.md
REFERENCE = {"prog_carries": 0.82, "aerials_won": 0.81, "sca": 0.79, "take_ons_won": 0.79, "key_passes": 0.77,
             "clearances": 0.76, "touches": 0.75, "prog_passes": 0.71, "xag": 0.67, "tackles": 0.65,
             "recoveries": 0.61, "npxg": 0.53, "int_blocks": 0.52}
MAX_DROP = 0.10

# Наша метрика -> колонки PitchAPI (складываются)
COLUMNS = {
    "npxg": ["npxg"], "xag": ["creation.xag"], "key_passes": ["passing.key_passes"], "sca": ["creation.sca"],
    "prog_passes": ["passing.progressive_passes"], "prog_carries": ["carrying.progressive_carries"],
    "take_ons_won": ["carrying.take_ons_won"], "touches": ["touches"], "tackles": ["defending.tackles"],
    "int_blocks": ["defending.interceptions", "defending.blocks"], "clearances": ["defending.clearances"],
    "recoveries": ["recoveries"], "aerials_won": ["defending.aerials_won"],
}


def read_pitchapi(folder: Path = OUT, leagues=tuple(TOP5)) -> pd.DataFrame:
    table = pd.concat([pd.read_parquet(f) for f in sorted(folder.glob("*.parquet"))], ignore_index=True)
    return table[table.league.isin(leagues)]


def pitchapi_seasons(matches: pd.DataFrame) -> pd.DataFrame:
    """Сумма по матчам -> значения на 90 минут. Пустой npxG означает, что ударов не было."""
    values = matches[["player_id", "name", "minutes"]].copy()
    for metric, columns in COLUMNS.items():
        values[metric] = matches[columns].fillna(0).sum(axis=1)
    out = values.groupby("player_id").agg(name=("name", "first"), minutes=("minutes", "sum"),
                                          **{m: (m, "sum") for m in COLUMNS})
    for metric in COLUMNS:
        out[metric] = out[metric] / out.minutes * 90
    return out.reset_index()


def fbref_season(rows: pd.DataFrame, season: int = 2025) -> pd.DataFrame:
    """Строки S6 одного сезона -> значения на 90 минут на игрока. Вратарей в модели нет."""
    part = rows[(rows.Season_End_Year == season) & ~rows.Pos.str.startswith("GK", na=False)].copy()
    part["int_blocks"] = part.interceptions + part.blocks
    metrics = list(COLUMNS)
    out = part.groupby(["Player", "born"], dropna=False)[["Min_Playing", *metrics]].sum().reset_index()
    for metric in metrics:
        out[metric] = out[metric] / out.Min_Playing * 90
    return out.rename(columns={"Player": "name", "Min_Playing": "minutes"})


def match_by_name(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """Пары только при имени, единственном с обеих сторон: даты рождения в PitchAPI нет."""
    def keyed(df: pd.DataFrame) -> pd.DataFrame:
        return df.assign(key=df.name.map(normalize_name)).drop_duplicates("key", keep=False)

    return keyed(old).merge(keyed(new), on="key", suffixes=("_fbref", "_pitchapi"))


def repeatability(pairs: pd.DataFrame) -> pd.DataFrame:
    both = pairs[(pairs.minutes_fbref >= MIN_MINUTES) & (pairs.minutes_pitchapi >= MIN_MINUTES)]
    rows = []
    for metric in ADVANCED:
        corr = both[f"{metric}_fbref"].corr(both[f"{metric}_pitchapi"])
        rows.append({"metric": metric, "players": len(both), "corr": corr, "reference": REFERENCE[metric],
                     "ratio": both[f"{metric}_pitchapi"].mean() / both[f"{metric}_fbref"].mean(),
                     "keep": bool(corr >= REFERENCE[metric] - MAX_DROP)})
    return pd.DataFrame(rows)


def bridge_report(check_list: Path | None = None) -> str:
    old = fbref_season(to_club_rows(read_raw(RAW / S6_FILE)))
    new = pitchapi_seasons(read_pitchapi())
    pairs = match_by_name(old, new)
    table = repeatability(pairs)
    if check_list:  # 100 случайных пар для проверки глазами, файл остаётся в data/
        columns = ["name_fbref", "born", "minutes_fbref", "name_pitchapi", "minutes_pitchapi", "player_id"]
        check_list.parent.mkdir(parents=True, exist_ok=True)
        pairs[columns].sample(min(100, len(pairs)), random_state=1).to_csv(check_list, index=False)
    played = old[old.minutes >= MIN_MINUTES]
    md = ["# Мост S6 2024/25 → PitchAPI 2025/26", "",
          f"Пар по имени: {len(pairs)}. Из игроков FBref с {MIN_MINUTES}+ минутами найдено "
          f"{played.name.map(normalize_name).isin(pairs.key).mean():.0%}. "
          f"Сравнение по {table.players.iloc[0]} игрокам, сыгравшим {MIN_MINUTES}+ минут в обоих сезонах.", "",
          "| Метрика | Повторяемость | Эталон FBref | Среднее PitchAPI / FBref | Решение |", "|---|---|---|---|---|"]
    md += [f"| {r.metric} | {r.corr:.2f} | {r.reference:.2f} | {r.ratio:.2f} | {'оставить' if r.keep else 'убрать'} |"
           for r in table.itertuples()]
    return "\n".join(md) + "\n"
