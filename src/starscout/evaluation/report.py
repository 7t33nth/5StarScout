"""Отчёт бэктеста в JSON и Markdown."""
import json
from pathlib import Path

import pandas as pd

from ..data.sources import PRICES_SHA256, S1_COMMIT, S2_COMMIT
from ..dataset import build
from ..features.build import feature_sets
from .backtest import season_label, walk_forward
from .metrics import mean_ic, pair_accuracy, paired_bootstrap, season_metrics


def run_backtest(df: pd.DataFrame | None = None) -> dict:
    """Бэктест на сезонах разработки. Возвращает отчёт словарём."""
    df = build() if df is None else df
    sets = feature_sets(df)
    pred, folds = walk_forward(df, sets)
    names = list(sets)
    base, full = names[1], names[-1]
    return {"sources": {"S1": S1_COMMIT, "S2": S2_COMMIT, "prices_sha256": PRICES_SHA256},
            "folds": folds, "features": sets[full],
            "mean_spearman": {m: round(mean_ic(pred, m), 3) for m in names},
            "pair_accuracy": {m: round(pair_accuracy(pred, m), 3) for m in names},
            "full_vs_baseline_by_player": paired_bootstrap(pred, full, base, "player_id"),
            "full_vs_baseline_by_club": paired_bootstrap(pred, full, base, "club"),
            "by_season": season_metrics(pred, names).round(3).to_dict("records")}


def to_markdown(report: dict) -> str:
    def fmt(value, spec: str) -> str:
        return "" if value is None or pd.isna(value) else format(value, spec)

    lines = ["# Отчёт бэктеста", "", "## Разбиение по датам", "",
             "| Тест | Дата решения | Обучение | Последняя цель в обучении | Кандидатов |", "|---|---|---|---|---|"]
    lines += [f"| {f['test_season']} | {f['prediction_cutoff']} | {', '.join(f['train_seasons'])} | "
              f"{f['train_max_label_date']} | {f['candidates']} |" for f in report["folds"]]
    lines += ["", "## Результаты по сезонам", "",
              "| Сезон | Модель | Порядок | Топ-10%: сумма | без лучшего | медиана | вдвое | подешевели |",
              "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {season_label(r['season'])} | {r['model']} | {fmt(r.get('spearman'), '.2f')} | "
              f"×{r['sum_ratio']:.2f} | {fmt(r.get('sum_ratio_wo_best'), '.2f')} | ×{r['median']:.2f} | "
              f"{r['doubled']:.0%} | {r['declined']:.0%} |" for r in report["by_season"]]
    b = report["full_vs_baseline_by_player"]
    lines += ["", f"Полная модель против главного бейзлайна: {b['diff']:+.3f} (95% интервал {b['lo']:+.3f}…"
              f"{b['hi']:+.3f}, бутстрэп по игрокам, всего три сезона)."]
    return "\n".join(lines) + "\n"


def write_report(report: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "backtest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str),
                                       encoding="utf-8")
    (out / "backtest.md").write_text(to_markdown(report), encoding="utf-8")
