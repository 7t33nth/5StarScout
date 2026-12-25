import gzip
import json
import sqlite3

import numpy as np
import pandas as pd
import pytest

from starscout.service import journal
from starscout.service.exam_map import outcome
from starscout.service.maps import season_maps
from starscout.service.roles import role
from starscout.service.site import price_band
from starscout.service.update import REQUIRED, BadDataError, publish, update, validate


@pytest.fixture
def conn(tmp_path):
    """Соединение с журналом во временном файле."""
    connection = journal.connect(tmp_path / "journal.sqlite")
    yield connection
    connection.close()


def predictions_frame(**overrides) -> pd.DataFrame:
    """Две строки прогноза; у второй пустая цена."""
    rows = pd.DataFrame({
        "made_at": ["2026-07-15T00:00:00+00:00"] * 2,
        "cutoff": ["2026-07-15"] * 2,
        "model_version": ["v1"] * 2,
        "git_commit": ["abc123"] * 2,
        "data_sha256": ["deadbeef"] * 2,
        "player_id": [1, 2],
        "score": [0.5, 0.7],
        "rank": [1, 2],
        "price_used": [1e6, np.nan],
        "price_date": ["2026-07-01", None],
        "price_is_estimated": [0, 1],
    })
    for column, value in overrides.items():
        rows[column] = value
    return rows[journal.PREDICTION_COLUMNS]


def outcomes_frame(prediction_id: int = 1) -> pd.DataFrame:
    """Одна строка результата проверки."""
    return pd.DataFrame({"prediction_id": [prediction_id], "checked_at": ["2026-08-01T00:00:00+00:00"],
                         "price_then": [1.2e6], "price_then_date": ["2026-08-01"]})


def make_rows(matches=("m1",), players: int = 22) -> pd.DataFrame:
    """Полный кадр статистики: все обязательные колонки заполнены."""
    rows = []
    for match in matches:
        for player in range(players):
            row = {"league": "Тестовая лига", "season": "2026/2027", "match_id": match, "date": "2026-08-01",
                   "player_id": player, "name": f"Игрок {player}", "team": "Клуб"}
            for column in REQUIRED:
                row.setdefault(column, 1.0)
            rows.append(row)
    return pd.DataFrame(rows)[REQUIRED]


def test_read_after_add_predictions(conn):
    """Добавленные прогнозы видны в чтении."""
    journal.add_predictions(conn, predictions_frame())
    result = journal.read(conn)
    assert len(result) == 2
    assert result["player_id"].tolist() == [1, 2]
    assert result["score"].tolist() == [0.5, 0.7]


@pytest.mark.parametrize("sql", ["UPDATE predictions SET score = 0.1", "DELETE FROM predictions"])
def test_predictions_immutable(conn, sql):
    """Изменять и удалять прогнозы нельзя."""
    journal.add_predictions(conn, predictions_frame())
    with pytest.raises((sqlite3.IntegrityError, sqlite3.DatabaseError)):
        conn.execute(sql)


@pytest.mark.parametrize("sql", ["UPDATE prediction_outcomes SET price_then = 0", "DELETE FROM prediction_outcomes"])
def test_outcomes_immutable(conn, sql):
    """Изменять и удалять результаты проверки нельзя."""
    journal.add_predictions(conn, predictions_frame())
    journal.add_outcomes(conn, outcomes_frame())
    with pytest.raises((sqlite3.IntegrityError, sqlite3.DatabaseError)):
        conn.execute(sql)


def test_duplicate_prediction_rejected(conn):
    """Повтор (cutoff, model_version, player_id) не перезаписывает старую строку."""
    journal.add_predictions(conn, predictions_frame())
    with pytest.raises((sqlite3.IntegrityError, sqlite3.DatabaseError)):
        journal.add_predictions(conn, predictions_frame(score=0.99))
    result = journal.read(conn)
    assert len(result) == 2
    assert result.loc[result.player_id == 1, "score"].item() == 0.5


def test_outcome_for_unknown_prediction_rejected(conn):
    """Результат к несуществующему прогнозу не принимается."""
    with pytest.raises((sqlite3.IntegrityError, sqlite3.DatabaseError)):
        journal.add_outcomes(conn, outcomes_frame(prediction_id=999))


def test_nan_price_stored_as_null(conn):
    """Пустая цена прогноза хранится как NULL."""
    journal.add_predictions(conn, predictions_frame())
    value = conn.execute("SELECT price_used FROM predictions WHERE player_id = 2").fetchone()[0]
    assert value is None
    assert pd.isna(journal.read(conn).loc[1, "price_used"])


def test_columns_exported():
    """Списки колонок журнала доступны снаружи."""
    assert isinstance(journal.PREDICTION_COLUMNS, list)
    assert {"player_id", "score", "price_used", "price_is_estimated"} <= set(journal.PREDICTION_COLUMNS)
    assert journal.OUTCOME_COLUMNS == ["prediction_id", "checked_at", "price_then", "price_then_date"]


def test_validate_good_frame():
    """Правильный кадр проходит проверку."""
    validate(make_rows(matches=("m1", "m2")))


def test_validate_missing_column():
    """Кадр без обязательной колонки не проходит."""
    with pytest.raises(BadDataError):
        validate(make_rows().drop(columns=["league"]))


def test_validate_empty_column():
    """Кадр с почти пустой колонкой не проходит."""
    frame = make_rows()
    frame.loc[frame.index % 2 == 0, "minutes"] = np.nan
    with pytest.raises(BadDataError):
        validate(frame)


def test_validate_few_players():
    """Матч с малым числом игроков не проходит."""
    with pytest.raises(BadDataError):
        validate(make_rows(players=21))


def test_publish_appends_and_dedups(tmp_path):
    """Повторный матч не дублируется, новые строки дописываются."""
    first = make_rows(matches=("m1",))
    first["minutes"] = 90
    publish(first, tmp_path)
    second = make_rows(matches=("m1", "m2"))
    second["minutes"] = 45
    publish(second, tmp_path)
    files = list(tmp_path.glob("*.parquet"))
    assert len(files) == 1
    saved = pd.read_parquet(files[0])
    assert len(saved) == 44
    assert not saved.duplicated(["match_id", "player_id"]).any()
    assert set(saved.loc[saved.match_id == "m1", "minutes"]) == {45}


def test_publish_bad_frame_keeps_file(tmp_path):
    """Плохой кадр не меняет уже опубликованный файл."""
    publish(make_rows(matches=("m1",)), tmp_path)
    path = next(tmp_path.glob("*.parquet"))
    before = path.read_bytes()
    with pytest.raises(BadDataError):
        publish(make_rows(players=10), tmp_path)
    assert path.read_bytes() == before


class BrokenClient:
    """Клиент, падающий на любом запросе, включая /leagues."""

    def get(self, *args, **kwargs):
        raise ValueError("нет сети")


def test_update_error_keeps_out_unchanged(tmp_path):
    """Ошибка клиента не создаёт и не меняет файлы в out."""
    with pytest.raises(ValueError):
        update(client=BrokenClient(), out=tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("value, expected", [
    (500000, "€0,5–1 млн"),
    (1000000, "€1–2 млн"),
    (10000000, "€5–10 млн"),
    (2e7, "вне диапазона"),
])
def test_price_band(value, expected):
    """Границы диапазонов оценки."""
    assert price_band(value) == expected


def test_second_list_excludes_stale_prices_and_main_list():
    """Во вторых дивизионах нужна оценка этого сезона и игрока нет в основном списке."""
    from starscout.service import second

    rng = np.random.default_rng(1)
    history = pd.DataFrame({"season": np.repeat([2022, 2023], 30), "player_id": np.arange(60), "age": 21,
                            "minutes": 2000, "starts": 20, "price_now": 2e6, "price_prev": 1e6,
                            "price_2y": 2e6 * rng.lognormal(size=60), "pos_DF": 1.0, "league_Serie A": 1.0})
    history["date_2y"] = pd.to_datetime((history.season + 2).astype(str) + "-07-01")
    history["date_now"] = pd.to_datetime(history.season.astype(str) + "-07-01")
    rows = history.head(3).drop(columns=["price_2y", "date_2y", "league_Serie A"]).assign(
        season=2026, player_id=[101.0, 102.0, 103.0], **{"league_Serie B": 1.0},
        date_now=pd.to_datetime(["2025-06-30", "2025-12-01", "2026-05-01"]))
    names = ["log_price", "price_growth", "no_prev_price", "touch_share", "club_price"]
    names += [f"z_{c}" for c in second_metrics()]
    for column in names:
        history[column] = rng.normal(size=len(history))
        rows[column] = 0.0
    ranked = second.predict_second(history, rows, exclude={103})
    assert ranked.player_id.tolist() == [102]
    assert ranked["rank"].tolist() == [1]


def second_metrics() -> list[str]:
    from starscout.config import METRICS

    return METRICS


def test_second_record_goes_to_separate_file(tmp_path):
    """Список вторых дивизионов пишется отдельно, с пометкой эксперимента, и не перезаписывается."""
    import json

    from starscout.service.record import record

    ranked = pd.DataFrame({"player_id": [7], "score": [0.1], "rank": [1], "price_now": [1e6],
                           "date_now": pd.to_datetime(["2025-12-01"]), "name": ["Игрок"], "club": ["Клуб"],
                           "league": ["Serie B"], "pos": ["MF"], "age": [20]})
    args = dict(public=tmp_path / "journal", database=tmp_path / "j.sqlite", commit="abc", data_sha256="x")
    target = record(ranked, 2026, second=True, **args)
    entry = json.loads(target.read_text(encoding="utf-8"))
    assert target.name == "2025-26-second.json"
    assert entry["experiment"] and entry["model_version"] == "v1-pitchapi-second"
    with pytest.raises(FileExistsError):
        record(ranked, 2026, second=True, **args)


def test_season_maps_sums_matches(tmp_path):
    """Матчи складываются по игроку, чужие игроки и автоголы не попадают."""
    shot = {"player": {"id": "p_a"}, "x": 90.04, "y": 30.0, "expected_goals": 0.17, "event_type": "Goal"}
    record = {"heatmaps": {"players": [{"player": {"id": "p_a"}, "cells": [[1, 2, 3]]},
                                       {"player": {"id": "p_other"}, "cells": [[0, 0, 9]]}]},
              "shots": {"periods": [{"period": "FirstHalf", "shots": [shot, shot | {"is_own_goal": True}]}]}}
    for name in ("m_1", "m_2"):
        (tmp_path / f"{name}.json.gz").write_bytes(gzip.compress(json.dumps(record).encode()))
    result = season_maps({"p_a": 7, "p_other": 8}, {7}, tmp_path)
    assert list(result) == [7]
    assert result[7]["m"] == 2
    assert result[7]["h"][1 * 12 + 2] == 6
    assert result[7]["s"] == [[90.0, 30.0, 17, 1]] * 2


@pytest.mark.parametrize(("pos", "detailed", "expected"), [
    ("DF", "Defender - Left-Back", "w"),
    ("DF", "Defender - Centre-Back", "c"),
    ("FW", "Attack - Right Winger", "w"),
    ("FW", "Attack - Centre-Forward", "c"),
    ("MF", "Midfield - Defensive Midfield", "d"),
    ("MF", "Attack - Left Winger", "a"),
    ("MF", "Midfield", None),
    ("DF", None, None),
])
def test_role(pos, detailed, expected):
    assert role(pos, detailed) == expected


@pytest.mark.parametrize(("growth", "expected"), [
    (0.5, "down"), (1.0, "up"), (1.9, "up"), (2.0, "double"), (float("nan"), "none"),
])
def test_exam_outcome(growth, expected):
    assert outcome(growth) == expected
