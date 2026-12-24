"""Отчёт о качестве данных: python -m starscout quality.

По сезонам экзамена здесь только полнота и давность оценок. Сами будущие цены не читаются.
"""
import pandas as pd

from .config import CUTOFF, EXAM_SEASONS, HORIZON, MAX_AGE, MIN_MINUTES, PRICE_MAX, PRICE_MIN, RAW
from .data.fbref_s6 import COLUMNS, ROW_KEY, S6_FILE, read_raw
from .data.prices import price_at, read_prices
from .data.sources import load_sources
from .data.valuations import compare_on_common_dates, read_valuations
from .dataset import build, build_full, load_all_prices
from .evaluation.backtest import season_label

COMPARE = ["minutes", "starts", "goals", "assists", *[c for c in COLUMNS if c not in ("goals", "assists")
                                                     and c not in ("interceptions", "blocks")], "int_blocks"]


def candidates(df: pd.DataFrame) -> pd.DataFrame:
    return df[(df.age <= MAX_AGE) & (df.minutes >= MIN_MINUTES) & df.price_now.between(PRICE_MIN, PRICE_MAX)]


def compare_sources(s1_table: pd.DataFrame, s6_table: pd.DataFrame) -> pd.DataFrame:
    """Одни и те же игроки и сезоны в S1 и S6, от 900 минут."""
    both = s1_table.merge(s6_table, on=["season", "player_id"], suffixes=("_s1", "_s6"))
    both = both[both.minutes_s1 >= MIN_MINUTES]
    rows = []
    for c in COMPARE:
        x, y = both[f"{c}_s1"], both[f"{c}_s6"]
        corr = [g[f"{c}_s1"].corr(g[f"{c}_s6"]) for _, g in both.groupby("season")]
        rows.append({"metric": c, "corr": sum(corr) / len(corr), "ratio": y.mean() / x.mean()})
    return pd.DataFrame(rows)


def price_age_at_horizon(cand: pd.DataFrame, prices: pd.DataFrame) -> pd.Series:
    """Давность последней оценки на дату проверки (через 2 года). Значения цен не используются."""
    dates = prices[["player_id", "price_date"]].assign(value=0)
    found = price_at(cand.reset_index(drop=True), dates, HORIZON)
    cutoff = pd.to_datetime((cand.reset_index(drop=True).season + HORIZON).astype(str) + "-" + CUTOFF)
    return (cutoff - found.price_date.sort_index()).dt.days


def table(header: list[str], rows: list[list]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(map(str, r)) + " |" for r in rows]


def quality_report() -> str:
    s1, s2 = load_sources(RAW)
    raw = read_raw(RAW / S6_FILE)
    full, missing = build_full()
    cand = candidates(full)
    prices_s2, prices_s4 = read_prices(s2), read_valuations(RAW / "player_valuations.csv")
    all_prices = load_all_prices(RAW, s2)
    common = compare_on_common_dates(prices_s2, prices_s4)

    md = ["# Качество данных", "", "## Дубли и пропуски в S6", "",
          f"- Строк в файле: {len(raw)}. Повторов «сезон + клуб + игрок»: {int(raw.duplicated(ROW_KEY).sum())}.",
          f"- Ненайденных на Transfermarkt игроков: {len(missing)} (список в data/processed/unmatched.csv).", ""]

    rows = []
    for season, g in full.groupby("season"):
        c = cand[cand.season == season]
        age_now = (pd.to_datetime(f"{season}-{CUTOFF}") - c.date_now).dt.days
        later = price_age_at_horizon(c, all_prices)
        if season + HORIZON > all_prices.price_date.max().year:
            later = later * float("nan")  # дата проверки ещё не наступила
        rows.append([season_label(season) + (" (экзамен)" if season in EXAM_SEASONS else ""), len(g), len(c),
                     f"{age_now.median():.0f}",
                     "-" if later.isna().all() else f"{later.notna().mean():.1%}",
                     "-" if later.isna().all() else f"{later.median():.0f}",
                     "-" if later.isna().all() else f"{(later > 180).mean():.1%}"])
    md += ["## Сезоны", ""]
    md += table(["Сезон", "Игроков", "Кандидатов", "Давность оценки, дней (медиана)", "Есть оценка через 2 года",
                 "Её давность, дней (медиана)", "Старше 180 дней"], rows)

    seasons = full.season.value_counts()
    matched = full.method.value_counts(normalize=True)
    md += ["", "## Сопоставление игроков", "",
           f"- Игрок-сезонов с найденным ID: {int(seasons.sum())}.",
           *[f"- Способ `{k}`: {v:.1%}." for k, v in matched.items()]]

    cmp = compare_sources(build(), full)
    md += ["", "## Сверка S6 с S1 (2017/18-2021/22, от 900 минут)", ""]
    md += table(["Метрика", "Корреляция (в среднем по сезонам)", "Среднее S6 / S1"],
                [[r.metric, f"{r['corr']:.3f}", f"{r.ratio:.2f}"] for _, r in cmp.iterrows()])

    md += ["", "## Цены S2 и S4", "",
           f"- Общих точек «игрок + дата»: {common['common']}, значения совпали в {common['equal_share']:.2%}.",
           f"- S2 заканчивается {prices_s2.price_date.max().date()}, S4 {prices_s4.price_date.max().date()}."]
    return "\n".join(md) + "\n"
