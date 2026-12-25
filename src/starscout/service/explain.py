"""Числа для раздела «Как это работает»: разбор модели на примере первого игрока списка.

Модель не меняется: берём ту же, что составила список, и раскладываем её балл на слагаемые.
"""
import pandas as pd

from ..config import MAX_AGE, METRICS, MIN_MINUTES, PRICE_MAX, PRICE_MIN
from .forecast import candidates, fit

# Признаки модели, собранные в понятные группы
GROUPS = {
    "Возраст": ["age"],
    "Цена сейчас": ["log_price"],
    "Изменение цены за год": ["price_growth", "no_prev_price"],
    "Минуты на поле": ["minutes", "starts"],
    "Атака": ["z_goals", "z_assists", "z_npxg", "z_xag", "z_key_passes", "z_sca"],
    "Работа с мячом": ["z_prog_passes", "z_prog_carries", "z_take_ons_won", "z_touches", "touch_share"],
    "Выигранные верховые мячи": ["z_aerials_won"],
    "Оборона": ["z_tackles", "z_int_blocks", "z_clearances", "z_recoveries"],
    "Цены одноклубников": ["club_price"],
    "Лига": ["league_"],
    "Позиция": ["pos_"],
}
EXAMPLE_STATS = {"z_npxg": "Опасность ударов (npxG)", "z_xag": "Опасность передач (xAG)",
                 "z_aerials_won": "Выигранные верховые мячи", "z_tackles": "Отборы"}


def group_of(column: str) -> str:
    for group, names in GROUPS.items():
        if any(column == name or (name.endswith("_") and column.startswith(name)) for name in names):
            return group
    raise KeyError(f"Признак без группы: {column}")


def funnel(total: int, found: pd.DataFrame) -> list[int]:
    """Сколько игроков остаётся после каждого условия.

    total — все полевые игроки сезона, found — те из них, кто нашёлся на Transfermarkt.
    """
    steps = [found]
    for keep in (lambda d: d.age <= MAX_AGE, lambda d: d.minutes >= MIN_MINUTES,
                 lambda d: d.price_now.between(PRICE_MIN, PRICE_MAX)):
        steps.append(steps[-1][keep(steps[-1])])
    return [total] + [len(step) for step in steps]


def clipped_share(df: pd.DataFrame, season: int) -> float:
    """Сколько процентов z-оценок сезона упёрлось в границу ±3 (у игроков от 600 минут)."""
    values = df[(df.season == season) & (df.minutes >= 600)][[f"z_{c}" for c in METRICS]]
    return float((values.abs() >= 3).to_numpy().mean() * 100)


def contributions(df: pd.DataFrame, season: int, player_id: int) -> tuple[float, float, dict[str, float]]:
    """Начальное значение модели, балл игрока и вклад каждой группы признаков в этот балл."""
    model, columns, _ = fit(df, season)
    test = candidates(df, season)
    row = test[test.player_id == player_id][columns]
    scaler, regression = model[0], model[-1]
    parts = pd.Series(scaler.transform(row)[0] * regression.coef_, index=columns)
    grouped = parts.groupby(parts.index.map(group_of)).sum()
    return float(regression.intercept_), float(model.predict(row)[0]), grouped.to_dict()


def how_data(df: pd.DataFrame, rows: pd.DataFrame, entry: dict, season: int) -> dict:
    """rows — строки игрок × клуб из статистики сезона, entry — запись журнала этого сезона."""
    first = entry["players"][0]
    player_id = first["tm_id"]
    model, columns, train = fit(df, season)
    start, score, parts = contributions(df, season, player_id)
    row = df[(df.season == season) & (df.player_id == player_id)].iloc[0]
    field = rows[rows.Pos.isin(["DF", "MF", "FW"])]
    lost = field[field.player_id.isna()].pitch_id.nunique()
    found = df[(df.season == season) & df.player_id.notna()]
    same = round(score, 4) == first["score"]  # пересчёт обязан совпасть с журналом
    if not same:
        print(f"Внимание: балл {score:.4f} не совпал с журналом ({first['score']}), график вклада не показан")
    return {"name": first["name"], "club": first["club"], "pos": first["pos"], "age": first["age"],
            "price_band": first["price_band"], "score": first["score"], "funnel": funnel(len(found) + lost, found),
            "method": rows[rows.player_id == player_id].method.iloc[0], "features": len(columns),
            "train_rows": len(train),
            "train_seasons": [int(train.season.min()), int(train.season.max())],
            "stats": {label: round(float(row[column]), 1) for column, label in EXAMPLE_STATS.items()},
            "start": round(start, 2), "clipped": clipped_share(df, season),
            "mean_age": float(model[0].mean_[columns.index("age")]),
            "age_part": float((row.age - model[0].mean_[columns.index("age")]) / model[0].scale_[columns.index("age")]
                              * model[-1].coef_[columns.index("age")]),
            "second": entry["players"][1]["score"], "air": float(row.aerials_won),
            "air_mean": float(df[(df.season == season) & (df.pos == row.pos) & (df.minutes >= 600)].aerials_won.mean()),
            "parts": {name: round(value, 2) for name, value in parts.items()} if same else None}
