"""Тесты сезонного слоя PitchAPI и функции прогноза кандидатов.

Данные синтетические, без обращения к файлам и сети.
"""
import numpy as np
import pandas as pd
import pytest

from starscout.data import pitchapi_season as ps
from starscout.service import forecast as fc
from starscout.service.record import record

# Признаки, которые ждёт прогноз от последнего набора в feature_sets
FEATURES = ["age", "pos_MF", "league_X", "log_price", "price_growth", "no_prev_price",
            "minutes", "starts", "z_goals", "touch_share", "club_price"]


def test_position_mapping():
    """Номер позиции в составе переводится в позицию FBref."""
    assert ps.position(0) == "GK"
    assert ps.position(11) == "GK"
    assert ps.position(1) == "DF"
    assert ps.position(2) == "MF"
    assert ps.position(3) == "FW"
    assert ps.position(71) == "DF"   # защитник по ID
    assert ps.position(79) == "DF"
    assert ps.position(50) == "DF"   # любой номер меньше 62 — защитник
    assert ps.position(70) == "MF"   # обычный полузащитник
    assert ps.position(100) == "FW"  # всё, что 100 и больше, — нападающий
    assert ps.position(82) == "FW"   # нападающий по ID


def test_similar_names():
    """Похожесть имён: вложенность слов или совпадение фамилии и первой буквы имени."""
    assert ps._similar_names("vinicius", "vinicius junior")
    assert ps._similar_names("m odegaard", "martin odegaard")
    assert not ps._similar_names("john", "doe")
    assert not ps._similar_names("a b", "c d")


def _matches_frame() -> pd.DataFrame:
    """Две строки одного игрока и одна строка второго, все нужные колонки действий."""
    return pd.DataFrame(
        {
            "player_id": [1, 1, 2],
            "league": ["Premier League", "Premier League", "LaLiga"],
            "position_id": [2, 2, 3],
            "minutes_basic": [500, 600, 700],
            "started": [1, 0, 1],
            "name": ["Alice", "Alice", "Bob"],
            "team": ["TeamX", "TeamX", "TeamY"],
            "goals": [1, 2, 0],
            "passing.assists": [0, 1, 0],
            "npxg": [0.5, 0.3, 0.0],
            "creation.xag": [0, 0, 0],
            "passing.key_passes": [2, 1, 0],
            "creation.sca": [3, 2, 0],
            "passing.progressive_passes": [4, 1, 0],
            "carrying.progressive_carries": [5, 0, 0],
            "carrying.take_ons_won": [0, 0, 0],
            "touches": [30, 20, 10],
            "defending.tackles": [1, 0, 0],
            "defending.interceptions": [0, 0, 0],
            "defending.blocks": [0, 0, 0],
            "defending.clearances": [0, 0, 0],
            "defending.aerials_won": [0, 0, 0],
            "recoveries": [0, 0, 0],
        }
    )


def test_club_rows_aggregation():
    """Сумма по матчам в одну строку игрок × клуб, позиция — по большинству минут."""
    out = ps.club_rows(_matches_frame())

    assert set(out["pitch_id"]) == {1, 2}
    assert list(out.columns[:3]) == ["pitch_id", "Squad", "Comp"]

    row1 = out[out["pitch_id"] == 1].iloc[0]
    assert row1["Squad"] == "TeamX"
    assert row1["Comp"] == "Premier League"
    assert row1["Player"] == "Alice"
    assert row1["Min_Playing"] == 1100
    assert row1["Starts_Playing"] == 1
    assert row1["goals"] == 3
    # колонка PitchAPI passing.assists переименована в метрику assists
    assert row1["assists"] == 1
    assert row1["touches"] == 50
    assert row1["Pos"] == "MF"

    row2 = out[out["pitch_id"] == 2].iloc[0]
    assert row2["Squad"] == "TeamY"
    assert row2["Comp"] == "La Liga"
    assert row2["Min_Playing"] == 700
    assert row2["goals"] == 0
    assert row2["Pos"] == "FW"


def test_club_rows_drops_non_top5_and_zero_minutes():
    """Матчи вне топ-5 лиг и игроки без минут в результат не попадают."""
    matches = _matches_frame()
    matches.loc[2, "league"] = "Eredivisie"
    extra = matches.iloc[[0]].copy()
    extra["player_id"] = 3
    extra["name"] = "Carl"
    extra["team"] = "TeamZ"
    extra["minutes_basic"] = 0
    out = ps.club_rows(pd.concat([matches, extra], ignore_index=True))

    assert set(out["pitch_id"]) == {1}


def test_match_to_transfermarkt_exact_and_similar():
    """Точное имя с тем же клубом, то же имя в другом клубе и похожее имя в том же клубе."""
    rows = pd.DataFrame(
        {
            "pitch_id": [100, 101, 102, 103],
            "Player": ["John Doe", "Mark Smith", "Mike Brown", "Peter Jones"],
            "Squad": ["TeamA", "TeamB", "TeamB", "TeamB"],
        }
    )
    profiles = pd.DataFrame(
        {
            "player_id": [1, 2, 3, 4, 5],
            "player_name": ["John Doe", "Mark Smith", "Michael Brown", "Peter Jones", "Mark Smith"],
            "date_of_birth": ["1990-01-01", "1992-02-02", "1995-03-03", "1994-04-04", "1996-05-05"],
        }
    )
    # Mark Smith есть в двух клубах, поэтому по имени он не находится однозначно
    recent = pd.DataFrame(
        {
            "player_id": [1, 2, 3, 4, 5],
            "club_id": [10, 21, 20, 20, 22],
            "comp": ["GB1", "GB1", "GB1", "GB1", "GB1"],
        }
    )
    known = pd.DataFrame({"name": pd.Series(dtype=str), "player_id": pd.Series(dtype="int64")})

    out = ps.match_to_transfermarkt(rows, profiles, recent, known)

    by_pitch = dict(zip(out.pitch_id, out.player_id, strict=True))
    method = dict(zip(out.pitch_id, out.method, strict=True))

    # точное имя и тот же клуб
    assert by_pitch[100] == 1
    assert method[100] == "name_club"
    assert by_pitch[103] == 4
    assert method[103] == "name_club"
    # то же имя, но другой клуб — не принимаем
    assert 101 not in by_pitch
    # похожее имя в том же клубе
    assert by_pitch[102] == 3
    assert method[102] == "club_similar_name"
    # один игрок Transfermarkt не может достаться двум строкам
    assert not out.player_id.duplicated().any()


def test_match_to_transfermarkt_ignores_other_leagues():
    """Игрок, которого оценивали только вне топ-5, в поиске не участвует."""
    rows = pd.DataFrame({"pitch_id": [100], "Player": ["John Doe"], "Squad": ["TeamA"]})
    profiles = pd.DataFrame({"player_id": [1], "player_name": ["John Doe"],
                             "date_of_birth": ["1990-01-01"]})
    recent = pd.DataFrame({"player_id": [1], "club_id": [10], "comp": ["NL1"]})
    known = pd.DataFrame({"name": pd.Series(dtype=str), "player_id": pd.Series(dtype="int64")})

    out = ps.match_to_transfermarkt(rows, profiles, recent, known)
    assert out.empty


def _frame(future_price_2y: float = 5e5, future_date_2y: str = "2025-09-01") -> pd.DataFrame:
    """Таблица игроков: две обучающие строки, одна строка с целью после отсечки и кандидаты.

    Строка player_id=3 имеет season+HORIZON <= 2025, но дату будущей цены после 15 июля 2025,
    поэтому в обучение попасть не должна.
    """
    return pd.DataFrame(
        {
            "player_id": [1, 2, 3, 10, 11, 12, 13],
            "season": [2021, 2021, 2023, 2025, 2025, 2025, 2025],
            "age": [24, 26, 23, 24, 33, 24, 24],
            "minutes": [1500, 1200, 900, 900, 900, 300, 900],
            "price_now": [1e6, 2e6, 1.5e6, 1e6, 1e6, 1e6, 5e7],
            "date_now": pd.to_datetime(["2021-07-01", "2021-07-01", "2023-07-01", "2025-07-01",
                                        "2025-07-01", "2025-07-01", "2025-07-01"]),
            "price_2y": [2e6, 1e6, future_price_2y, 3e6, 3e6, 3e6, 3e6],
            "date_2y": pd.to_datetime(["2022-09-01", "2023-01-15", future_date_2y, "2027-07-01",
                                       "2027-07-01", "2027-07-01", "2027-07-01"]),
            "pos_MF": [1] * 7,
            "league_X": [0] * 7,
            "log_price": [np.log(1e6)] * 7,
            "price_growth": [0.1] * 7,
            "no_prev_price": [0] * 7,
            "starts": [15] * 7,
            "z_goals": [0.0] * 7,
            "touch_share": [0.05] * 7,
            "club_price": [1e6] * 7,
        }
    )


def _patch_forecast(monkeypatch):
    """Подменяет константы отбора, набор признаков и модель, чтобы тест не зависел от настроек."""
    monkeypatch.setattr(fc, "MAX_AGE", 30)
    monkeypatch.setattr(fc, "MIN_MINUTES", 600)
    monkeypatch.setattr(fc, "PRICE_MIN", 1e5)
    monkeypatch.setattr(fc, "PRICE_MAX", 1e7)
    monkeypatch.setattr(fc, "CUTOFF", "07-15")
    monkeypatch.setattr(fc, "HORIZON", 2)
    monkeypatch.setattr(fc, "feature_sets", lambda frame: {"last": list(FEATURES)})

    created = []

    class FakeRidge:
        """Запоминает обучающую выборку и предсказывает её среднее."""

        def fit(self, X, y):
            self.X = X.copy()
            self.y = y.copy()
            self.mean = float(np.mean(y))
            return self

        def predict(self, X):
            return np.full(len(X), self.mean)

    def factory():
        created.append(FakeRidge())
        return created[-1]

    monkeypatch.setattr(fc, "ridge", factory)
    return created


def test_predict_ignores_unavailable_future_prices(monkeypatch):
    """Будущая цена, датированная позже 15 июля сезона, не влияет на обучение и на оценки."""
    created = _patch_forecast(monkeypatch)

    first = fc.predict(_frame(), 2025)

    assert len(created) == 1
    # в обучении только две строки: строка с поздней датой отсечена
    assert len(created[0].y) == 2
    assert list(first.player_id) == [10]
    assert list(first["rank"]) == [1]

    second = fc.predict(_frame(future_price_2y=9e6, future_date_2y="2026-03-01"), 2025)

    assert len(created) == 2
    assert len(created[1].y) == 2
    assert np.allclose(first.score.to_numpy(), second.score.to_numpy())


def test_predict_excludes_candidates_outside_limits(monkeypatch):
    """Кандидаты вне рамок возраста, цены и минут в список не попадают."""
    _patch_forecast(monkeypatch)

    out = fc.predict(_frame(), 2025)

    # 1 и 2 — прошлые сезоны, 3 — другая дата, 11 — возраст, 12 — минуты, 13 — цена
    assert set(out.player_id) == {10}
    assert out.score.notna().all()

    # если ослабить только возраст, появляется 33-летний игрок, но не остальные
    monkeypatch.setattr(fc, "MAX_AGE", 40)
    wide = fc.predict(_frame(), 2025)

    assert set(wide.player_id) == {10, 11}
    assert list(wide["rank"]) == [1, 2]


def test_record_writes_once(tmp_path):
    """Прогноз записывается один раз, повтор не меняет ни файл, ни базу."""
    ranked = pd.DataFrame({"player_id": [1], "rank": [1], "score": [0.5], "name": ["Игрок"], "club": ["Клуб"],
                           "league": ["La Liga"], "pos": ["MF"], "age": [21], "price_now": [2e6],
                           "date_now": pd.to_datetime(["2025-06-01"])})
    args = {"public": tmp_path / "journal", "database": tmp_path / "j.sqlite", "commit": "abc", "data_sha256": "x"}
    path = record(ranked, 2025, **args)
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        record(ranked, 2025, **args)
    assert path.read_bytes() == before
    assert b"2000000" not in before  # точная оценка не публикуется
