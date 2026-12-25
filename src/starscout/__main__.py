"""Команды проекта: python -m starscout <команда>."""
import argparse

from .analytics.bridge import bridge_report
from .config import PROCESSED, ROOT
from .data.photos import run as load_photos
from .data.pitchapi import run as load_pitchapi
from .data.pitchapi_maps import run as load_maps
from .dataset import build_full
from .evaluation.analysis import analysis_report
from .evaluation.exam import load_exam_data, run_exam
from .evaluation.exam import to_markdown as exam_markdown
from .evaluation.report import run_backtest, to_markdown, write_report
from .evaluation.transfers import run_transfer_check
from .quality import quality_report
from .service.forecast import predict, with_live_season
from .service.publish import publish_site
from .service.record import PUBLIC, record
from .service.second import in_main_list, predict_second, second_table
from .service.update import update

COMMANDS = ["dataset", "backtest", "quality", "pitchapi", "analyze", "exam", "site", "update", "bridge", "forecast",
            "transfers", "forecast-second", "maps", "photos"]


def main() -> None:
    ap = argparse.ArgumentParser(prog="starscout")
    ap.add_argument("command", choices=COMMANDS)
    command = ap.parse_args().command
    if command == "dataset":
        df, missing = build_full()
        PROCESSED.mkdir(parents=True, exist_ok=True)
        df.to_parquet(PROCESSED / "dataset.parquet", index=False)
        missing.to_csv(PROCESSED / "unmatched.csv", index=False)
        print(f"Строк: {len(df)}, файл: data/processed/dataset.parquet")
        print(f"Не найдено на Transfermarkt: {len(missing)}, список: data/processed/unmatched.csv")
    elif command == "pitchapi":
        load_pitchapi()
    elif command == "maps":
        load_maps()
    elif command == "photos":
        load_photos()
    elif command == "analyze":
        out = ROOT / "reports" / "model_analysis.md"
        out.parent.mkdir(exist_ok=True)
        out.write_text(analysis_report(build_full()[0]), encoding="utf-8")
        print(out.read_text(encoding="utf-8"))
    elif command == "exam":
        print(exam_markdown(run_exam(load_exam_data)))
    elif command == "forecast":
        df = with_live_season(build_full()[0])[0]
        for season in (2025, 2026):  # запись одноразовая: повторный запуск вызовет ошибку
            print(f"Записан прогноз: {record(predict(df, season), season)}")
    elif command == "forecast-second":
        history = build_full()[0]
        exclude = in_main_list(PUBLIC / "2025-26.json")
        ranked = predict_second(history, second_table(history)[0], exclude)
        print(f"Записан прогноз: {record(ranked, 2026, second=True)}")
    elif command == "site":
        print(f"Сайт собран: {publish_site()}")
    elif command == "update":
        print(f"Добавлено матчей: {update()}")
    elif command == "transfers":
        out = ROOT / "reports" / "transfer_check.md"
        out.parent.mkdir(exist_ok=True)
        out.write_text(run_transfer_check(), encoding="utf-8")
        print(out.read_text(encoding="utf-8"))
    elif command == "bridge":
        out = ROOT / "reports" / "bridge.md"
        out.parent.mkdir(exist_ok=True)
        out.write_text(bridge_report(PROCESSED / "bridge_check.csv"), encoding="utf-8")
        print(out.read_text(encoding="utf-8"))
    elif command == "quality":
        out = ROOT / "reports" / "data_quality.md"
        out.parent.mkdir(exist_ok=True)
        out.write_text(quality_report(), encoding="utf-8")
        print(out.read_text(encoding="utf-8"))
    else:
        report = run_backtest()
        write_report(report, ROOT / "reports")
        print(to_markdown(report))


if __name__ == "__main__":
    main()
