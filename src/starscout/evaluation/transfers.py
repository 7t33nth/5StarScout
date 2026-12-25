"""Дополнительная проверка на реальных суммах трансферов (docs/TRANSFER_CHECK_PLAN.md).

Придумана после экзамена: модель, правила и итог экзамена она не меняет.
"""
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import CUTOFF, EXAM_SEASONS, HORIZON, MAX_AGE, MAX_PRICE_AGE, PRICE_MAX, PRICE_MIN, RAW
from ..data.sources import PROFILES, load_sources
from ..dataset import load_all_prices
from ..features.build import feature_sets
from .backtest import season_label, walk_forward
from .exam import load_exam_data
from .metrics import mean_ic, paired_bootstrap, spearman, top

TRANSFERS = "transfers.csv"
TRANSFERS_SHA256 = "5331311c6ec68c2c7a9c22979aff7d6f6fd2cefd96201d1bcfb35998a9d244ae"
DEV_SEASONS = (2020, 2021, 2022)
MIN_SALES = 30
SINCE = "2018-07-15"
STATUSES = ["платный", "неизвестная сумма", "только нулевые", "не переходил"]


def read_transfers(path: Path) -> pd.DataFrame:
    """Трансферы S4: пустая сумма значит «неизвестна», ноль — бесплатно или аренда."""
    t = pd.read_csv(path, usecols=["player_id", "transfer_date", "transfer_fee"], parse_dates=["transfer_date"])
    return t.dropna(subset=["transfer_date"]).sort_values("transfer_date", kind="stable")


def window_sales(cand: pd.DataFrame, transfers: pd.DataFrame, horizon: int = HORIZON) -> pd.DataFrame:
    """Для каждого кандидата: что с ним было после 15 июля и не позже 15 июля через horizon лет.

    Добавляет status, fee и deal_date (первый платный переход) и deal_year (1 или 2).
    """
    cand = cand.reset_index(drop=True)
    start = pd.to_datetime(cand.season.astype(str) + "-" + CUTOFF)
    keys = pd.DataFrame({"row": cand.index, "player_id": cand.player_id, "start": start,
                         "end": pd.to_datetime((cand.season + horizon).astype(str) + "-" + CUTOFF)})
    moves = keys.merge(transfers, on="player_id")
    moves = moves[(moves.transfer_date > moves.start) & (moves.transfer_date <= moves.end)]
    paid = moves[moves.transfer_fee > 0].sort_values("transfer_date", kind="stable").groupby("row").first()
    out = cand.assign(fee=paid.transfer_fee.reindex(cand.index),
                      deal_date=paid.transfer_date.reindex(cand.index))
    out["status"] = np.select(
        [out.fee.notna(), cand.index.isin(moves[moves.transfer_fee.isna()].row), cand.index.isin(moves.row)],
        STATUSES[:3], default=STATUSES[3])
    later = out.deal_date > pd.to_datetime((cand.season + 1).astype(str) + "-" + CUTOFF)
    out["deal_year"] = np.where(out.fee.notna(), np.where(later, 2, 1), np.nan)
    return out


def sold_target(sales: pd.DataFrame) -> pd.DataFrame:
    """Проданные с целью y: ln(сумма / price_now) минус медиана того же сезона и года сделки.

    Обычная цель модели (рост оценки) остаётся в колонке y_value.
    """
    s = sales[sales.status == "платный"].copy()
    s["y_value"] = s.y
    s["log_fee_ratio"] = np.log(s.fee / s.price_now)
    s["y"] = s.log_fee_ratio - s.groupby(["season", "deal_year"]).log_fee_ratio.transform("median")
    return s.reset_index(drop=True)


def verdict(sold: pd.DataFrame, full: str, base: str, interval: dict) -> str:
    """Правило из плана: решают экзаменационные сезоны."""
    seasons = [g for _, g in sold[sold.season.isin(EXAM_SEASONS)].groupby("season")]
    if len(seasons) < len(EXAM_SEASONS) or min(len(g) for g in seasons) < MIN_SALES:
        return "Сделок слишком мало"
    wins = sum(spearman(g[full], g.y) > spearman(g[base], g.y) for g in seasons)
    if interval["diff"] <= 0:
        return "Не подтверждается"
    if wins == len(seasons) and interval["lo"] > 0:
        return "Подтверждается"
    return "Не противоречит, но не доказано"


def auc(score: pd.Series, flag: pd.Series) -> float:
    """Как часто у случайного проданного прогноз выше, чем у случайного непроданного."""
    n, k = len(flag), int(flag.sum())
    if k in (0, n):
        return float("nan")
    return float((score.rank()[flag.astype(bool)].sum() - k * (k + 1) / 2) / (k * (n - k)))


def deals_vs_value(transfers: pd.DataFrame, prices: pd.DataFrame, since: str = SINCE) -> pd.DataFrame:
    """Платные сделки с оценкой до перехода (before) и после него (after, 31–365 дней)."""
    deals = transfers[(transfers.transfer_fee > 0) & (transfers.transfer_date >= since)].copy()
    deals["transfer_date"] = deals.transfer_date.astype("datetime64[ns]")
    deals = deals.sort_values("transfer_date")
    prices = prices.sort_values("price_date")
    deals = pd.merge_asof(deals, prices.rename(columns={"value": "before"}), left_on="transfer_date",
                          right_on="price_date", by="player_id", allow_exact_matches=False,
                          tolerance=pd.Timedelta(days=MAX_PRICE_AGE)).drop(columns="price_date")
    deals["limit"] = deals.transfer_date + pd.Timedelta(days=365)
    deals = pd.merge_asof(deals.sort_values("limit"), prices.rename(columns={"value": "after"}), left_on="limit",
                          right_on="price_date", by="player_id", tolerance=pd.Timedelta(days=365 - 31))
    deals = deals.dropna(subset=["before"]).drop(columns=["price_date", "limit"])
    return deals.assign(ratio=deals.transfer_fee / deals.before)


def ratio_stats(deals: pd.DataFrame) -> dict:
    r = deals.ratio
    out = {"n": len(r), "median": r.median(), "q25": r.quantile(0.25), "q75": r.quantile(0.75),
           "over_125": (r >= 1.25).mean(), "over_150": (r >= 1.5).mean(),
           "under_080": (r <= 0.8).mean(), "under_067": (r <= 0.67).mean()}
    for key, part in (("up", deals[r >= 1.25]), ("down", deals[r <= 0.8])):
        part = part.dropna(subset=["after"])
        closed = np.log(part.after / part.before) / np.log(part.ratio)
        reached = part.after >= part.transfer_fee if key == "up" else part.after <= part.transfer_fee
        out[key] = {"n": len(part), "closed": closed.median(), "reached": reached.mean(),
                    "unchanged": (part.after == part.before).mean()}
    return out


def evaluate(df: pd.DataFrame, transfers: pd.DataFrame) -> dict:
    sets = feature_sets(df)
    names = list(sets)
    base, full = names[1], names[-1]
    pred, _ = walk_forward(df, sets, test_seasons=list(DEV_SEASONS + EXAM_SEASONS))
    sales = window_sales(pred, transfers)
    sold = sold_target(sales)
    exam = sold[sold.season.isin(EXAM_SEASONS)].reset_index(drop=True)
    by_season = {}
    for t, g in sales.groupby("season"):
        s = sold[sold.season == t]
        flag = g.status == "платный"
        by_season[t] = {
            "candidates": len(g), "status": {k: int((g.status == k).sum()) for k in STATUSES},
            "spearman_fee": {m: spearman(s[m], s.y) for m in names},
            "spearman_value": {m: spearman(s[m], s.y_value) for m in names},
            "spearman_value_all": {m: spearman(g[m], g.y) for m in names},
            "auc_sale": {m: auc(g[m], flag) for m in names},
            "fee_sum_all": s.fee.sum() / s.price_now.sum(),
            "fee_sum_top": {m: _top_sum(g, m) for m in (base, full)},
            "groups": {label: {"n": len(p), "age": p.age.median(), "minutes": p.minutes.median(),
                               "price": p.price_now.median(), "growth_before": p.price_growth.median(),
                               "growth_after": p.growth.median()}
                       for label, p in (("проданы", g[flag]), ("остальные", g[~flag]))}}
    intervals = {key: paired_bootstrap(exam, full, base, col)
                 for key, col in (("by_player", "player_id"), ("by_club", "club"))}
    return {"names": names, "by_season": by_season, "intervals": intervals,
            "mean_fee": {m: mean_ic(exam, m) for m in names},
            "exam_check": {m: mean_ic(pred[pred.season.isin(EXAM_SEASONS)], m) for m in names},
            "sold": {season_label(t): int(n) for t, n in sold.groupby("season").size().items()},
            "verdict": verdict(sold, full, base, intervals["by_player"])}


def _top_sum(g: pd.DataFrame, col: str) -> tuple[int, float]:
    """Проданные из верхних 10% списка: сколько их и сумма сделок ÷ сумма оценок."""
    k = top(g, col)
    k = k[k.status == "платный"]
    return len(k), float(k.fee.sum() / k.price_now.sum()) if len(k) else float("nan")


def to_markdown(result: dict, ratios: dict[str, dict]) -> str:
    names = result["names"]
    base, full = names[1], names[-1]
    seasons = result["by_season"]

    def table(key: str) -> list[str]:
        head = "| Модель | " + " | ".join(season_label(t) for t in seasons) + " |"
        rows = [f"| {m} | " + " | ".join(f"{seasons[t][key][m]:.3f}" for t in seasons) + " |" for m in names]
        return [head, "|---" * (len(seasons) + 1) + "|", *rows]

    lines = ["# Дополнительная проверка на суммах трансферов", "",
             "Придумана после экзамена. Модель и итог экзамена не менялись.",
             "2019/20–2021/22 — сезоны разработки, 2022/23 и 2023/24 — экзаменационные.", "",
             f"**Вывод по правилу из плана: {result['verdict']}.**", "",
             "## Кто из кандидатов куда переходил за два года", "",
             "| Сезон | Кандидатов | " + " | ".join(STATUSES) + " |", "|---" * 6 + "|"]
    lines += [f"| {season_label(t)} | {s['candidates']} | " + " | ".join(str(s['status'][k]) for k in STATUSES) + " |"
              for t, s in seasons.items()]
    lines += ["", "## Порядок по сумме сделки (Спирмен среди проданных)", "", *table("spearman_fee")]
    lines += ["", "Среднее по экзаменационным сезонам: "
              + ", ".join(f"{m} {result['mean_fee'][m]:.3f}" for m in names) + ".", ""]
    for key, label in (("by_player", "по игрокам"), ("by_club", "по клубам")):
        b = result["intervals"][key]
        lines.append(f"- Полная модель минус главный бейзлайн, бутстрэп {label}: {b['diff']:+.3f}, "
                     f"интервал {b['lo']:+.3f}…{b['hi']:+.3f}.")
    lines += ["", "## Те же проданные, обычная цель (рост оценки)", "", *table("spearman_value")]
    lines += ["", "## Все кандидаты, обычная цель (для сравнения)", "", *table("spearman_value_all")]
    lines += ["", "## Сумма сделок ÷ сумма оценок на дату прогноза", "",
              f"| Сезон | Все проданные | Верхние 10%: {base} | Верхние 10%: {full} |", "|---|---|---|---|"]
    lines += [f"| {season_label(t)} | ×{s['fee_sum_all']:.2f} | "
              + " | ".join(f"×{ratio:.2f} ({n} прод.)" for n, ratio in (s["fee_sum_top"][m] for m in (base, full)))
              + " |" for t, s in seasons.items()]
    lines += ["", "## Предсказывает ли модель сам факт платной продажи (AUC)", "", *table("auc_sale")]
    lines += ["", "## Проданные и остальные (медианы)", "",
              "| Сезон | Группа | Игроков | Возраст | Минуты | Оценка, €млн "
              "| Рост оценки за год до | за два года после |",
              "|---" * 8 + "|"]
    for t, s in seasons.items():
        lines += [f"| {season_label(t)} | {label} | {p['n']} | {p['age']:.0f} | {p['minutes']:.0f} | "
                  f"{p['price'] / 1e6:.1f} | ×{np.exp(p['growth_before']):.2f} | ×{p['growth_after']:.2f} |"
                  for label, p in s["groups"].items()]
    lines += ["", "## Сумма сделки и оценка (все платные трансферы с июля 2018)", "",
              "| | " + " | ".join(ratios) + " |", "|---" * (len(ratios) + 1) + "|"]
    for label, key, fmt in (("Сделок", "n", "{:.0f}"), ("Сумма / оценка, медиана", "median", "{:.2f}"),
                            ("Нижний квартиль", "q25", "{:.2f}"), ("Верхний квартиль", "q75", "{:.2f}"),
                            ("Заплатили на 25% больше и выше", "over_125", "{:.0%}"),
                            ("в 1,5 раза и выше", "over_150", "{:.0%}"),
                            ("Заплатили 0,8 оценки и меньше", "under_080", "{:.0%}"),
                            ("0,67 и меньше", "under_067", "{:.0%}")):
        lines.append(f"| {label} | " + " | ".join(fmt.format(r[key]) for r in ratios.values()) + " |")
    for key, title in (("up", "Дорогие сделки (от 1,25)"), ("down", "Дешёвые сделки (до 0,8)")):
        lines.append(f"| **{title}**: есть оценка после | " + " | ".join(str(r[key]['n']) for r in ratios.values())
                     + " |")
        for label, sub in (("какую часть разрыва закрыла оценка, медиана", "closed"),
                           ("оценка дошла до суммы сделки", "reached"), ("оценка не изменилась", "unchanged")):
            lines.append(f"| {label} | " + " | ".join(f"{r[key][sub]:.0%}" for r in ratios.values()) + " |")
    return "\n".join(lines) + "\n"


def run_transfer_check(root: Path = RAW) -> str:
    path = root / TRANSFERS
    if hashlib.sha256(path.read_bytes()).hexdigest() != TRANSFERS_SHA256:
        raise ValueError(f"Файл трансферов не тот, что в плане: {path}")
    df = load_exam_data()
    transfers = read_transfers(path)
    result = evaluate(df, transfers)
    s1, s2 = load_sources(root)
    prices = load_all_prices(root, s2)
    deals = deals_vs_value(transfers, prices)
    profiles = pd.read_csv(s2 / PROFILES, usecols=["player_id", "date_of_birth"])
    born = pd.to_datetime(profiles.date_of_birth, errors="coerce")
    age = (deals.transfer_date - deals.player_id.map(dict(zip(profiles.player_id, born, strict=True)))).dt.days / 365.25
    young = deals[(age < MAX_AGE + 1) & deals.before.between(PRICE_MIN, PRICE_MAX)]
    ratios = {"Все": ratio_stats(deals), "До 25 лет, оценка €0,5–10 млн": ratio_stats(young)}
    text = to_markdown(result, ratios)
    check = ", ".join(f"{m} {v:.3f}" for m, v in result["exam_check"].items())
    return text + f"\nСверка с экзаменом (средний Спирмен всех кандидатов по росту оценки): {check}.\n"
