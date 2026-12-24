"""Тесты на маленьких синтетических таблицах, без файлов из data/ и без сети."""
import pandas as pd

from starscout.data.fbref_s6 import COLUMNS, drop_duplicate_rows, season_end_year, to_club_rows
from starscout.data.matching import (
    drop_wrong_birth_year,
    from_profiles,
    match_players,
    normalize_name,
    read_manual,
    unique_pairs,
    unmatched,
)
from starscout.data.prices import attach_prices
from starscout.data.valuations import combine_prices, compare_on_common_dates, read_valuations


def _s6_row(**over):
    """Одна строка S6 со всеми нужными колонками."""
    row = {
        "season": 1718, "league": "ENG-Premier League", "team": "Arsenal", "player": "A", "born_": 1990,
        "pos_": "MF", "age_": 25, "Playing Time_Min": 900, "Playing Time_Starts": 10,
    }
    row.update({column: 1.0 for column in COLUMNS.values()})
    row.update(over)
    return row


def test_drop_duplicate_rows_keeps_most_filled():
    """Из двух копий игрока в клубе остаётся та, где меньше пропусков."""
    full = _s6_row()
    sparse = _s6_row(**{"Performance_Gls": float("nan"), "Performance_Ast": float("nan")})
    out = drop_duplicate_rows(pd.DataFrame([sparse, full]))
    assert len(out) == 1
    assert out.iloc[0]["Performance_Gls"] == 1.0
    assert out.iloc[0]["Performance_Ast"] == 1.0


def test_season_end_year():
    """1718 -> 2018."""
    assert list(season_end_year(pd.Series([1718, 2425]))) == [2018, 2025]


def test_to_club_rows_renames_league_and_drops_zero_minutes():
    """Лига без префикса страны, строки без минут выброшены, метрики переименованы."""
    raw = pd.DataFrame([_s6_row(), _s6_row(player="B", **{"Playing Time_Min": 0})])
    out = to_club_rows(raw)
    assert list(out.Player) == ["A"]
    assert out.Comp.iloc[0] == "Premier League"
    assert out.Season_End_Year.iloc[0] == 2018
    assert out.Min_Playing.iloc[0] == 900
    assert out.goals.iloc[0] == 1.0


def test_normalize_name_diacritics_and_punctuation():
    """Акценты, ø и знаки убираются."""
    assert normalize_name("Ødegaard, M.") == "odegaard m"
    assert normalize_name("Müller") == "muller"
    assert normalize_name("  N'Golo   Kanté ") == "n golo kante"


def test_unique_pairs_drops_ambiguous_pairs():
    """Пара «имя + год», за которой два игрока, не используется."""
    df = pd.DataFrame({"name_key": ["a", "a", "b"], "born": [1990.0, 1990.0, 1991.0], "player_id": [1, 2, 3]})
    out = unique_pairs(df, "player_id")
    assert list(out.player_id) == [3]


def test_from_profiles_strips_suffix_and_drops_ambiguous():
    """Хвост « (10)» снимается, неоднозначная пара отбрасывается."""
    profiles = pd.DataFrame({
        "player_id": [1, 2, 3, 4],
        "player_name": ["Miroslav Klose (10)", "John Smith", "John Smith", "Solo Player"],
        "date_of_birth": ["1978-06-09", "1990-01-01", "1990-01-01", "1995-05-05"],
    })
    out = from_profiles(profiles)
    ids = set(out.player_id)
    assert 1 in ids
    assert 2 not in ids and 3 not in ids
    assert 4 in ids
    assert set(out.method) == {"name_birth"}


def test_match_players_first_source_wins():
    """Первый источник в списке главнее."""
    rows = pd.DataFrame({"Player": ["Alpha"], "born": [1990], "Min_Playing": [900],
                         "Squad": ["A"], "Season_End_Year": [2018]})
    first = pd.DataFrame({"name_key": ["alpha"], "born": [1990.0], "player_id": [1], "method": ["mapping"]})
    second = pd.DataFrame({"name_key": ["alpha"], "born": [1990.0], "player_id": [2], "method": ["name_birth"]})
    out = match_players(rows, [first, second])
    assert out.player_id.iloc[0] == 1
    assert out.method.iloc[0] == "mapping"


def test_unmatched_sorted_by_minutes():
    """В ручную проверку: сначала те, кто больше играл."""
    rows = pd.DataFrame({
        "Player": ["A", "B", "B", "C"],
        "born": [1990, 1991, 1991, 1992],
        "Min_Playing": [100, 500, 700, 200],
        "Squad": ["X", "Y", "Z", "W"],
        "Season_End_Year": [2018, 2018, 2019, 2018],
        "player_id": [None, None, None, 5],
    })
    out = unmatched(rows)
    assert list(out.Player) == ["B", "A"]
    assert out.minutes.iloc[0] == 1200


def test_read_manual_missing_file(tmp_path):
    """Без файла — пустая таблица с нужными колонками."""
    out = read_manual(tmp_path / "manual.csv")
    assert out.empty
    assert list(out.columns) == ["name_key", "born", "player_id", "method"]


def test_read_manual_normalizes_names(tmp_path):
    """Имя из ручного файла нормализуется, метод — manual."""
    path = tmp_path / "manual.csv"
    path.write_text('player,born,player_id\n"Ødegaard, M.",1998,7\n', encoding="utf-8")
    out = read_manual(path)
    assert out.name_key.iloc[0] == "odegaard m"
    assert out.method.iloc[0] == "manual"


def test_read_valuations_shifts_date_and_drops_zero(tmp_path):
    """Дата сдвигается на день назад, нулевые оценки выброшены."""
    path = tmp_path / "valuations.csv"
    path.write_text("player_id,date,market_value_in_eur\n1,2022-05-10,1000000\n2,2022-05-10,0\n", encoding="utf-8")
    out = read_valuations(path)
    assert len(out) == 1
    assert out.player_id.iloc[0] == 1
    assert out.price_date.iloc[0] == pd.Timestamp("2022-05-09")
    assert out.value.iloc[0] == 1000000
    assert out.price_date.dtype == "datetime64[ns]"


def test_compare_on_common_dates():
    """На общих датах значения совпадают."""
    s2 = pd.DataFrame({"player_id": [1, 2], "price_date": pd.to_datetime(["2020-01-01", "2020-01-01"]),
                       "value": [10, 20]})
    s4 = pd.DataFrame({"player_id": [1], "price_date": pd.to_datetime(["2020-01-01"]), "value": [10]})
    result = compare_on_common_dates(s2, s4)
    assert result["common"] == 1
    assert result["equal_share"] == 1.0


def test_combine_prices_keeps_only_newer_s4():
    """Из второго источника берутся только даты после последней даты первого."""
    s2 = pd.DataFrame({"player_id": [1, 1], "price_date": pd.to_datetime(["2020-01-01", "2020-06-01"]),
                       "value": [10, 20]})
    s4 = pd.DataFrame({"player_id": [1, 1], "price_date": pd.to_datetime(["2020-06-01", "2020-09-01"]),
                       "value": [20, 30]})
    out = combine_prices(s2, s4)
    assert list(out.value) == [10, 20, 30]
    assert out.price_date.max() == pd.Timestamp("2020-09-01")


def _prices(dates, values):
    """Цены с датой в datetime64[ns], как в S2."""
    return pd.DataFrame({"player_id": [1] * len(dates),
                         "price_date": pd.to_datetime(dates).astype("datetime64[ns]"),
                         "value": values})


def test_attach_prices_fills_prev_and_now():
    """Прошлая и текущая цены находятся вместе с датами."""
    prices = _prices(["2023-05-01", "2024-06-01"], [500000.0, 1000000.0])
    df = pd.DataFrame({"season": [2024], "player_id": [1]})
    out = attach_prices(df, prices, unlocked=True)
    assert out.price_prev.iloc[0] == 500000.0
    assert out.date_prev.iloc[0] == pd.Timestamp("2023-05-01")
    assert out.price_now.iloc[0] == 1000000.0


def test_attach_prices_future_empty_when_cutoff_far():
    """Дата решения больше чем на 45 дней позже последней цены — будущая цена пуста."""
    prices = _prices(["2024-06-01"], [1000000.0])
    df = pd.DataFrame({"season": [2024], "player_id": [1]})
    out = attach_prices(df, prices, unlocked=True)
    assert out.price_now.iloc[0] == 1000000.0
    assert pd.isna(out.price_1y.iloc[0])
    assert pd.isna(out.date_1y.iloc[0])


def test_mapping_with_wrong_birth_year_is_dropped():
    """Пара из S3 отбрасывается, если в профиле другой год рождения."""
    table = pd.DataFrame({"name_key": ["a", "b", "c"], "born": [1997.0, 1997.0, 1997.0], "player_id": [1, 2, 3]})
    profiles = pd.DataFrame({"player_id": [1, 2, 3], "date_of_birth": ["1998-01-01", "1988-05-05", None]})
    assert drop_wrong_birth_year(table, profiles).player_id.tolist() == [1, 3]
