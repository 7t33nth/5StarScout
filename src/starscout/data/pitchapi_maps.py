"""Удары и тепловые карты PitchAPI по матчам, нужны только для картинок на сайте.

В модель эти данные не идут. Ответы лежат в data/raw/pitchapi_maps (в git не попадают),
поэтому после обрыва загрузка продолжается с места остановки.
"""
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from ..config import RAW
from .pitchapi import OUT, Client, QuotaError

CACHE = RAW / "pitchapi_maps"


def match_ids(folder: Path = OUT) -> list[str]:
    """Все матчи, по которым уже есть статистика игроков."""
    ids = set()
    for path in folder.glob("*.parquet"):
        ids.update(pd.read_parquet(path, columns=["match_id"]).match_id)
    return sorted(ids)


def load_match(client: Client, match_id: str, cache: Path = CACHE) -> None:
    path = cache / f"{match_id}.json.gz"
    if path.exists():
        return
    record = {name: client.get(f"/matches/{match_id}/{name}") for name in ("shots", "heatmaps")}
    cache.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(gzip.compress(json.dumps(record, ensure_ascii=False).encode()))
    temporary.replace(path)  # файл появляется только целиком


def run(workers: int = 4) -> None:
    client, ids = Client(), match_ids()
    try:
        with ThreadPoolExecutor(workers) as pool:
            for done, _ in enumerate(pool.map(lambda m: load_match(client, m), ids), start=1):
                if done % 200 == 0:
                    print(f"Матчей {done} из {len(ids)}, запросов за день {client.used}", flush=True)
    except QuotaError as error:
        print(error)
    print(f"В кэше {len(list(CACHE.glob('*.json.gz')))} матчей из {len(ids)}")


if __name__ == "__main__":
    run()
