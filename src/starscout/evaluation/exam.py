"""Экзамен на сезонах 2022/23 и 2023/24: запускается один раз и только после тега protocol-frozen."""
import hashlib
import json
from pathlib import Path

import pandas as pd

from ..config import EXAM_SEASONS, MAX_AGE, MIN_MINUTES, PRICE_MAX, PRICE_MIN, RAW, ROOT
from ..data.fbref_s6 import S6_FILE
from ..dataset import MANUAL_MATCHES, build_full
from ..features.build import feature_sets
from ..guard import check_test_seasons
from .backtest import season_label, walk_forward
from .metrics import mean_ic, paired_bootstrap, season_metrics, spearman

REPORT = ROOT / "reports" / "exam.md"

# Версии файлов из протокола. S1 и S2 закреплены коммитами в data/sources.py
EXAM_FILES = {
    S6_FILE: "298ee166002a5fc8759000d8c739cd046c85adbea51f2a17716cbdb19725db45",
    "player_valuations.csv": "9caf4ff707905f71463a04253c5ac640b3ff9575e07912fd7c50365697efa47d",
}


class ExamDataError(RuntimeError):
    """Данные не те, что записаны в протоколе."""


class ExamAlreadyRunError(RuntimeError):
    """Отчёт экзамена уже есть: второй запуск не допускается."""


def missing_outcomes(df: pd.DataFrame, seasons: tuple[int, ...]) -> dict[str, list[dict]]:
    """Кандидаты без оценки через два года: они не должны исчезать молча."""
    cand = df[df.season.isin(seasons) & (df.age <= MAX_AGE) & (df.minutes >= MIN_MINUTES)
              & df.price_now.between(PRICE_MIN, PRICE_MAX)]
    return {season_label(s): g[g.price_2y.isna()].sort_values("name")[["name", "club"]].to_dict("records")
            for s, g in cand.groupby("season")}


def check_exam_files(root: Path = RAW, manual: Path = MANUAL_MATCHES, expected: dict = EXAM_FILES) -> None:
    """Экзамен считается только на файлах из протокола и без ручных соответствий."""
    for name, digest in expected.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise ExamDataError(f"Файл не тот, что в протоколе: {name}")
    if manual.exists():
        raise ExamDataError(f"Протокол не допускает ручных соответствий на экзамене: {manual}")


def load_exam_data() -> pd.DataFrame:
    check_exam_files()
    return build_full()[0]


def verdict(wins: int, total: int) -> str:
    """Правило из протокола, §6."""
    if wins == total:
        return "Гипотеза поддержана"
    if wins == 0:
        return "Гипотеза не подтвердилась"
    return "Результат неоднозначный"


def evaluate(df: pd.DataFrame, seasons: tuple[int, ...] = EXAM_SEASONS) -> dict:
    check_test_seasons(seasons)
    sets = feature_sets(df)
    names = list(sets)
    base, full = names[1], names[-1]
    pred, folds = walk_forward(df, sets, test_seasons=list(seasons))
    by_season = {season_label(t): {m: spearman(g[m], g.y) for m in names} for t, g in pred.groupby("season")}
    wins = sum(values[full] > values[base] for values in by_season.values())
    return {"folds": folds, "spearman": by_season, "mean_spearman": {m: mean_ic(pred, m) for m in names},
            "top": season_metrics(pred, names).round(3).to_dict("records"),
            "by_player": paired_bootstrap(pred, full, base, "player_id"),
            "by_club": paired_bootstrap(pred, full, base, "club"),
            "missing_outcomes": missing_outcomes(df, seasons), "verdict": verdict(wins, len(by_season))}


def to_markdown(result: dict) -> str:
    names = list(result["mean_spearman"])
    seasons = list(result["spearman"])
    lines = ["# Экзамен", "", f"**Итог: {result['verdict']}.**", "", "## Порядок (корреляция Спирмена)", "",
             "| Модель | " + " | ".join(seasons) + " | Среднее |", "|---" * (len(seasons) + 2) + "|"]
    lines += [f"| {m} | " + " | ".join(f"{result['spearman'][s][m]:.3f}" for s in seasons)
              + f" | {result['mean_spearman'][m]:.3f} |" for m in names]
    lines += ["", "## Верхние 10% списка", "",
              "| Сезон | Модель | Сумма | Без лучшего | Медиана | Вдвое | Подешевели |",
              "|---|---|---|---|---|---|---|"]
    for r in result["top"]:
        rest = r.get("sum_ratio_wo_best")
        rest = "" if rest is None or pd.isna(rest) else f"×{rest:.2f}"
        lines.append(f"| {season_label(r['season'])} | {r['model']} | ×{r['sum_ratio']:.2f} | {rest} | "
                     f"×{r['median']:.2f} | {r['doubled']:.0%} | {r['declined']:.0%} |")
    lines += ["", "## Разница полной модели с главным бейзлайном", ""]
    for key, label in (("by_player", "по игрокам"), ("by_club", "по клубам")):
        b = result[key]
        lines.append(f"- Бутстрэп {label}: {b['diff']:+.3f}, интервал {b['lo']:+.3f}…{b['hi']:+.3f}.")
    lines += ["", "## Кандидаты без оценки через два года", ""]
    for season, players in result["missing_outcomes"].items():
        lines.append(f"- {season}: {len(players)}.")
        lines += [f"  - {p['name']} ({p['club']})" for p in players]
    return "\n".join(lines) + "\n"


def run_exam(load_data, report: Path = REPORT, seasons: tuple[int, ...] = EXAM_SEASONS) -> dict:
    """load_data — функция, возвращающая таблицу. Она вызывается только после всех проверок."""
    check_test_seasons(seasons)
    if report.exists():
        raise ExamAlreadyRunError(f"Экзамен уже проведён: {report}")
    result = evaluate(load_data(), seasons)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.with_suffix(".json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str),
                                           encoding="utf-8")
    report.write_text(to_markdown(result), encoding="utf-8")
    return result
