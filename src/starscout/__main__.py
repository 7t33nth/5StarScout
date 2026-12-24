"""Команды проекта: python -m starscout <команда>."""
import argparse

from .config import PROCESSED, ROOT
from .dataset import build
from .evaluation.report import run_backtest, to_markdown, write_report


def main() -> None:
    ap = argparse.ArgumentParser(prog="starscout")
    ap.add_argument("command", choices=["dataset", "backtest"])
    command = ap.parse_args().command
    if command == "dataset":
        df = build()
        PROCESSED.mkdir(parents=True, exist_ok=True)
        df.to_parquet(PROCESSED / "dataset.parquet", index=False)
        print(f"Строк: {len(df)}, файл: data/processed/dataset.parquet")
    else:
        report = run_backtest()
        write_report(report, ROOT / "reports")
        print(to_markdown(report))


if __name__ == "__main__":
    main()
