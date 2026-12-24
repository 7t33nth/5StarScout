"""Журнал прогнозов: записи только добавляются. Изменить или удалить прогноз нельзя."""
import sqlite3
from pathlib import Path

import pandas as pd

PREDICTION_COLUMNS = ["made_at", "cutoff", "model_version", "git_commit", "data_sha256", "player_id", "score",
                      "rank", "price_used", "price_date", "price_is_estimated"]
OUTCOME_COLUMNS = ["prediction_id", "checked_at", "price_then", "price_then_date"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions (
    prediction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    made_at TEXT NOT NULL, cutoff TEXT NOT NULL, model_version TEXT NOT NULL, git_commit TEXT NOT NULL,
    data_sha256 TEXT NOT NULL, player_id INTEGER NOT NULL, score REAL NOT NULL, rank INTEGER NOT NULL,
    price_used REAL, price_date TEXT, price_is_estimated INTEGER NOT NULL,
    UNIQUE (cutoff, model_version, player_id)
);
CREATE TABLE IF NOT EXISTS prediction_outcomes (
    prediction_id INTEGER PRIMARY KEY REFERENCES predictions (prediction_id),
    checked_at TEXT NOT NULL, price_then REAL, price_then_date TEXT
);
"""

# Запрет изменений стоит в самой базе, а не только в коде
GUARDS = "".join(
    f"CREATE TRIGGER IF NOT EXISTS {table}_no_{action} BEFORE {action.upper()} ON {table} "
    f"BEGIN SELECT RAISE(ABORT, 'журнал только добавляется'); END;\n"
    for table in ("predictions", "prediction_outcomes") for action in ("update", "delete"))


def connect(path: Path | str) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA + GUARDS)
    return connection


def _append(connection: sqlite3.Connection, table: str, columns: list[str], rows: pd.DataFrame) -> None:
    # обычный INSERT: повтор вызовет ошибку, а не перезапишет строку (INSERT OR REPLACE обошёл бы запрет)
    marks = ", ".join("?" * len(columns))
    values = rows[columns].astype(object).where(rows[columns].notna(), None).values.tolist()
    with connection:  # всё или ничего
        connection.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})", values)


def add_predictions(connection: sqlite3.Connection, rows: pd.DataFrame) -> None:
    _append(connection, "predictions", PREDICTION_COLUMNS, rows)


def add_outcomes(connection: sqlite3.Connection, rows: pd.DataFrame) -> None:
    _append(connection, "prediction_outcomes", OUTCOME_COLUMNS, rows)


def read(connection: sqlite3.Connection) -> pd.DataFrame:
    """Прогнозы вместе с результатами проверки, где они уже есть."""
    return pd.read_sql("SELECT * FROM predictions LEFT JOIN prediction_outcomes USING (prediction_id) "
                       "ORDER BY cutoff, rank", connection)
