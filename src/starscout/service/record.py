"""Запись настоящих прогнозов в журнал.

Полный журнал (с точными оценками) лежит в data/journal.sqlite и в git не попадает.
В git кладётся открытая копия в journal/: место в списке и диапазон оценки. Её контрольная
сумма и история коммитов показывают, что прогноз не меняли задним числом.
"""
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from ..config import RAW, ROOT
from ..data.fbref_s6 import S6_FILE
from ..data.pitchapi import OUT
from ..data.sources import PRICES, load_sources
from ..evaluation.backtest import season_label
from . import journal
from .forecast import LIVE_SEASON, decision_date
from .site import price_band

PUBLIC = ROOT / "journal"
DATABASE = ROOT / "data" / "journal.sqlite"


def model_version(season: int, second: bool = False) -> str:
    version = "v1-pitchapi" if season == LIVE_SEASON else "v1"
    return version + "-second" if second else version


def data_files(season: int) -> list[Path]:
    _, s2 = load_sources(RAW)
    files = [RAW / S6_FILE, RAW / "player_valuations.csv", s2 / PRICES]
    return files + (sorted(OUT.glob("*.parquet")) if season == LIVE_SEASON else [])


def files_sha256(files: list[Path]) -> str:
    total = hashlib.sha256()
    for path in files:
        total.update(path.name.encode())
        total.update(hashlib.sha256(path.read_bytes()).digest())
    return total.hexdigest()


def clean_commit(root: Path = ROOT) -> str:
    """Текущий коммит. Записывать прогноз можно, только если код совпадает с ним."""
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout

    if git("status", "--porcelain", "--", "src").strip():
        raise RuntimeError("В src/ есть незакоммиченные изменения: сначала коммит, потом запись в журнал")
    return git("rev-parse", "HEAD").strip()


def record(ranked: pd.DataFrame, season: int, public: Path = PUBLIC, database: Path = DATABASE,
           commit: str | None = None, data_sha256: str | None = None, second: bool = False) -> Path:
    """Записывает список один раз. Повторная запись того же сезона вызывает ошибку.

    second — список вторых дивизионов: отдельный файл с пометкой «эксперимент».
    """
    suffix = "-second" if second else ""
    target = public / f"{season_label(season).replace('/', '-')}{suffix}.json"
    if target.exists():
        raise FileExistsError(f"Прогноз уже записан, менять его нельзя: {target}")
    commit = commit or clean_commit()
    data_sha256 = data_sha256 or files_sha256(data_files(season))
    made_at = datetime.now(UTC).isoformat(timespec="seconds")
    cutoff = str(decision_date(season).date())
    rows = pd.DataFrame({
        "made_at": made_at, "cutoff": cutoff, "model_version": model_version(season, second), "git_commit": commit,
        "data_sha256": data_sha256, "player_id": ranked.player_id, "score": ranked.score, "rank": ranked["rank"],
        "price_used": ranked.price_now, "price_date": ranked.date_now.dt.strftime("%Y-%m-%d"),
        "price_is_estimated": 0})
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = journal.connect(database)
    journal.add_predictions(connection, rows)
    connection.close()

    players = [{"rank": int(r["rank"]), "tm_id": int(r.player_id), "name": r["name"], "club": r.club,
                "league": r.league, "pos": r.pos, "age": int(r.age), "score": round(float(r.score), 4),
                "price_band": price_band(r.price_now), "price_date": str(r.date_now.date()),
                "price_is_estimated": False} for _, r in ranked.iterrows()]
    entry = {"season": season_label(season), "cutoff": cutoff, "made_at": made_at,
             "model_version": model_version(season, second), "git_commit": commit, "data_sha256": data_sha256,
             "check_date": str(decision_date(season + 2).date()), "players": players}
    if second:
        entry = {"experiment": True} | entry
    public.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(entry, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    sums = public / "SHA256SUMS"
    with sums.open("a", encoding="utf-8", newline="\n") as file:
        file.write(f"{hashlib.sha256(target.read_bytes()).hexdigest()}  {target.name}\n")
    return target
