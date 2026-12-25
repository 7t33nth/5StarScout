"""Проверки вспомогательных расчётов по трансферам на маленьких таблицах."""
import numpy as np
import pandas as pd
import pytest

from starscout.evaluation.transfers import auc, deals_vs_value, sold_target, verdict, window_sales


def test_window_sales_dates_first_paid_and_statuses():
    """Окно строго после 15 июля, первый платный переход и все статусы."""
    cand = pd.DataFrame({"player_id": [1, 2, 3, 4, 5, 6], "season": [2023] * 6})
    transfers = pd.DataFrame({
        "player_id": [1, 2, 3, 4, 4, 5, 6],
        "transfer_date": pd.to_datetime([
            "2023-07-15", "2025-07-15", "2025-07-16",
            "2023-08-01", "2024-01-01", "2023-09-01", "2023-10-01",
        ]),
        "transfer_fee": [5.0, 10.0, 7.0, 5.0, 8.0, np.nan, 0.0],
    }).sort_values("transfer_date")

    out = window_sales(cand, transfers).set_index("player_id")

    assert out.loc[1, "status"] == "не переходил"
    assert pd.isna(out.loc[1, "deal_date"])

    assert out.loc[2, "status"] == "платный"
    assert out.loc[2, "deal_date"] == pd.Timestamp("2025-07-15")
    assert out.loc[2, "deal_year"] == 2

    assert out.loc[3, "status"] == "не переходил"

    assert out.loc[4, "status"] == "платный"
    assert out.loc[4, "fee"] == 5.0
    assert out.loc[4, "deal_date"] == pd.Timestamp("2023-08-01")
    assert out.loc[4, "deal_year"] == 1

    assert out.loc[5, "status"] == "неизвестная сумма"
    assert np.isnan(out.loc[5, "fee"])
    assert np.isnan(out.loc[5, "deal_year"])

    assert out.loc[6, "status"] == "только нулевые"
    assert np.isnan(out.loc[6, "deal_year"])


def test_sold_target_keeps_paid_and_centers_by_season_and_year():
    """Остаются платные, y — логарифм отношения минус медиана группы."""
    sales = pd.DataFrame({
        "status": ["платный", "платный", "платный", "платный", "платный", "платный", "не переходил"],
        "y": [5.0, 6.0, 7.0, 1.0, 2.0, 3.0, 99.0],
        "fee": [10.0, 20.0, 40.0, 10.0, 100.0, 1000.0, 5.0],
        "price_now": [10.0] * 7,
        "season": [2023] * 7,
        "deal_year": [1, 1, 1, 2, 2, 2, 1],
    })

    sold = sold_target(sales)

    assert sold.status.tolist() == ["платный"] * 6
    assert sold.y_value.tolist() == [5.0, 6.0, 7.0, 1.0, 2.0, 3.0]
    assert sold.y.tolist() == pytest.approx([
        -np.log(2), 0.0, np.log(2),
        -np.log(10), 0.0, np.log(10),
    ])


def _sold(n=30, flat_base=None):
    """Собирает по n сделок в сезонах 2023 и 2024 с заданным порядком прогноза."""
    rows = []
    for season in (2023, 2024):
        for i in range(n):
            base = float(i) if season == flat_base else float(n - i)
            rows.append({"season": season, "y": float(i), "full": float(i), "base": base})
    return pd.DataFrame(rows)


def test_verdict_needs_enough_deals():
    """Меньше 30 сделок хотя бы в одном сезоне — проверка не проводится."""
    assert verdict(_sold(n=29), "full", "base", {"diff": 1.0, "lo": 1.0}) == "Сделок слишком мало"


def test_verdict_confirmed_when_both_seasons_win_and_interval_positive():
    """Полная модель лучше в обоих сезонах и нижняя граница интервала выше нуля."""
    assert verdict(_sold(), "full", "base", {"diff": 0.1, "lo": 0.01}) == "Подтверждается"


def test_verdict_needs_both_seasons_to_win():
    """Победа только в одном сезоне не даёт подтверждения."""
    sold = _sold(flat_base=2024)
    assert verdict(sold, "full", "base", {"diff": 0.1, "lo": 0.01}) == "Не противоречит, но не доказано"


def test_verdict_not_proven_when_interval_touches_zero():
    """Положительная разница без положительной нижней границы не доказывает эффект."""
    assert verdict(_sold(), "full", "base", {"diff": 0.1, "lo": 0.0}) == "Не противоречит, но не доказано"


def test_verdict_rejected_when_diff_not_positive():
    """Неположительная разница сразу отклоняет гипотезу."""
    assert verdict(_sold(), "full", "base", {"diff": 0.0, "lo": -0.1}) == "Не подтверждается"


def test_auc_perfect_and_reversed():
    """Идеальное разделение даёт 1, обратное — 0."""
    score = pd.Series([1.0, 2.0, 3.0, 4.0])
    assert auc(score, pd.Series([False, False, True, True])) == pytest.approx(1.0)
    assert auc(score, pd.Series([True, True, False, False])) == pytest.approx(0.0)


def test_auc_is_nan_without_both_classes():
    """Если все флаги одинаковы, AUC не определён."""
    score = pd.Series([1.0, 2.0, 3.0])
    assert np.isnan(auc(score, pd.Series([False, False, False])))
    assert np.isnan(auc(score, pd.Series([True, True, True])))


def test_deals_vs_value_before_after_and_ratio():
    """Оценка до сделки строго раньше даты, после — только через 31–365 дней."""
    transfers = pd.DataFrame({
        "player_id": [1, 2, 3, 4],
        "transfer_date": pd.to_datetime(["2020-01-01", "2021-01-01", "2021-06-01", "2021-07-01"]),
        "transfer_fee": [100.0, 50.0, 30.0, 0.0],
    }).sort_values("transfer_date")
    prices = pd.DataFrame({
        "player_id": [1, 1, 1, 2, 2, 4],
        "price_date": pd.to_datetime([
            "2019-12-31", "2020-01-01", "2020-06-01",
            "2020-12-31", "2021-01-11", "2021-06-01",
        ]).astype("datetime64[ns]"),
        "value": [50.0, 55.0, 200.0, 25.0, 100.0, 10.0],
    })

    deals = deals_vs_value(transfers, prices)
    by_id = deals.set_index("player_id")

    assert deals.player_id.tolist() == [1, 2]
    assert by_id.loc[1, "before"] == 50.0
    assert by_id.loc[1, "after"] == 200.0
    assert by_id.loc[1, "ratio"] == pytest.approx(2.0)
    assert by_id.loc[2, "before"] == 25.0
    assert pd.isna(by_id.loc[2, "after"])
    assert by_id.loc[2, "ratio"] == pytest.approx(2.0)
    assert 3 not in by_id.index
    assert 4 not in by_id.index
