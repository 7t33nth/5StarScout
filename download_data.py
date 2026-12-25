"""Скачивает S6 (статистика топ-5 лиг) и S4 (цены) в data/raw. Ключи не нужны.

S1 и S2 скачивает pilot_backtest.py.
"""
import gzip
import io
import shutil
import sys
import zipfile
from pathlib import Path

import requests

RAW = Path("data/raw")
KAGGLE = "https://www.kaggle.com/api/v1/datasets/download/"
R2 = "https://pub-e682421888d945d684bcae8890b0ec20.r2.dev/data/"


def fetch(url: str) -> bytes:
    r = requests.get(url, timeout=600)
    r.raise_for_status()
    return r.content


def from_kaggle(dataset: str, filename: str) -> None:
    with zipfile.ZipFile(io.BytesIO(fetch(KAGGLE + dataset))) as z:
        name = next(n for n in z.namelist() if n.endswith(filename))
        with z.open(name) as src, open(RAW / filename, "wb") as dst:
            shutil.copyfileobj(src, dst)


def from_r2(filename: str) -> None:
    (RAW / filename).write_bytes(gzip.decompress(fetch(R2 + filename + ".gz")))


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    s6, s4 = "Top5_League_Players_2017to2024_dataset.csv", "player_valuations.csv"
    deals = "transfers.csv"
    plan = {
        s6: [lambda: from_kaggle("emrey3lmaz/top-5-league-football-player-stats-2017-2025", s6)],
        s4: [lambda: from_r2(s4), lambda: from_kaggle("davidcariboo/player-scores", s4)],
        # трансферы из того же набора S4, нужны только для python -m starscout transfers
        deals: [lambda: from_r2(deals), lambda: from_kaggle("davidcariboo/player-scores", deals)],
    }
    failed = 0
    for name, ways in plan.items():
        if (RAW / name).exists():
            print(f"{name}: уже есть")
            continue
        for way in ways:
            try:
                way()
                print(f"{name}: скачан, {(RAW / name).stat().st_size / 1e6:.1f} МБ")
                break
            except Exception as e:  # пробуем следующий источник
                print(f"{name}: не вышло ({type(e).__name__}: {e})")
        else:
            failed += 1
    return failed


if __name__ == "__main__":
    sys.exit(main())
