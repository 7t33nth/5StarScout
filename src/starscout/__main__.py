"""Команды проекта: python -m starscout <команда>."""
import argparse

from .analytics.bridge import bridge_report
from .config import PROCESSED, ROOT
from .data.pitchapi import run as load_pitchapi
from .dataset import build_full
from .evaluation.report import run_backtest, to_markdown, write_report
from .quality import quality_report


def main() -> None:
    ap = argparse.ArgumentParser(prog="starscout")
    ap.add_argument("command", choices=["dataset", "backtest", "quality", "pitchapi", "bridge"])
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
