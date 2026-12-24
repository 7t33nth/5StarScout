"""Еженедельное обновление статистики: новые матчи, проверка, при ошибке остаётся прошлая версия."""
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from ..data.pitchapi import OUT, SECOND, TOP5, Client, build_tables, find_leagues, load_match

SEASON = "2026/2027"
REQUIRED = ["league", "season", "match_id", "date", "player_id", "name", "team", "minutes",
            "passing.progressive_passes", "passing.key_passes", "carrying.progressive_carries",
            "creation.sca", "creation.xag", "defending.tackles", "defending.clearances",
            "possession_value.xt_total", "touches", "recoveries"]


class BadDataError(RuntimeError):
    """Свежие данные не прошли проверку."""


def validate(new: pd.DataFrame) -> None:
    missing = [c for c in REQUIRED if c not in new]
    if missing:
        raise BadDataError(f"Поменялась схема, нет колонок: {missing}")
    empty = [c for c in REQUIRED if new[c].isna().mean() > 0.2]
    if empty:
        raise BadDataError(f"Колонки почти пустые: {empty}")
    players = new.groupby("match_id").size()
    if (players < 22).any():
        raise BadDataError(f"Неполные матчи: {players[players < 22].index.tolist()[:5]}")


def known_matches(out: Path) -> set[str]:
    return {m for f in out.glob("*.parquet") for m in pd.read_parquet(f, columns=["match_id"]).match_id}


def publish(new: pd.DataFrame, out: Path) -> None:
    """Дописывает проверенные строки. Файлы заменяются целиком, поэтому половины файла не бывает."""
    validate(new)
    out.mkdir(parents=True, exist_ok=True)
    for (league, season), part in new.groupby(["league", "season"]):
        name = f"{league}_{season}".replace(" ", "_").replace("/", "-").replace(".", "")
        path = out / f"{name}.parquet"
        if path.exists():
            part = pd.concat([pd.read_parquet(path), part]).drop_duplicates(["match_id", "player_id"], keep="last")
        temporary = path.with_suffix(".tmp")
        part.to_parquet(temporary, index=False, compression="zstd")
        temporary.replace(path)


def update(client: Client | None = None, out: Path = OUT, season: str = SEASON) -> int:
    """Возвращает число добавленных матчей. При любой ошибке файлы в out не меняются."""
    client = client or Client()
    done = known_matches(out)
    with tempfile.TemporaryDirectory() as folder:
        cache = Path(folder)
        for league, league_id in find_leagues(client, TOP5 | SECOND).items():
            found = client.get(f"/leagues/{league_id}/matches", season=season, status="played")
            for match in (found or {}).get("matches") or []:
                if match["id"] not in done:
                    load_match(client, match, league, season, cache)
        if not any(cache.glob("*.json.gz")):
            return 0
        new = build_tables(cache, cache / "tables")
        publish(new, out)
    stamp = {"updated_at": datetime.now(UTC).isoformat(timespec="seconds"), "last_match": str(new.date.max())}
    (out / "updated.json").write_text(json.dumps(stamp), encoding="utf-8")
    return new.match_id.nunique()
