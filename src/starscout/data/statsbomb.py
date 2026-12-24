"""Открытые данные StatsBomb (https://github.com/statsbomb/open-data): события матчей для xT.

Условия использования: указывать StatsBomb как источник и ставить их логотип при публикации.
"""
from pathlib import Path

import pandas as pd
import requests

from ..config import RAW

BASE = "https://raw.githubusercontent.com/statsbomb/open-data/b0bc9f22dd77c206ddedc1d742893b3bbe64baec/data"
PREMIER_LEAGUE_2015_16 = (2, 27)


def fetch(session: requests.Session, path: str) -> list:
    response = session.get(f"{BASE}/{path}", timeout=60)
    response.raise_for_status()
    return response.json()


def flatten(events: list) -> list[dict]:
    """Оставляет передачи, ведения и удары с игры (без стандартных положений)."""
    rows = []
    for e in events:
        name = e["type"]["name"]
        if name == "Pass":
            detail = e["pass"]
            if detail.get("type", {}).get("name") in {"Corner", "Free Kick", "Throw-in", "Kick Off", "Goal Kick"}:
                continue
            kind, end, success, goal = "pass", detail["end_location"], "outcome" not in detail, False
        elif name == "Carry":
            kind, end, success, goal = "carry", e["carry"]["end_location"], True, False
        elif name == "Shot":
            if e["shot"].get("type", {}).get("name") == "Penalty":
                continue
            kind, end, success = "shot", e["shot"]["end_location"], True
            goal = e["shot"]["outcome"]["name"] == "Goal"
        else:
            continue
        rows.append({"kind": kind, "player": e.get("player", {}).get("name"), "x": e["location"][0],
                     "y": e["location"][1], "end_x": end[0], "end_y": end[1], "success": success, "goal": goal})
    return rows


def load_events(competition: tuple[int, int] = PREMIER_LEAGUE_2015_16, cache: Path | None = None) -> pd.DataFrame:
    """Скачивает все матчи турнира и кэширует таблицу событий в data/raw."""
    cache = cache or RAW / f"statsbomb_{competition[0]}_{competition[1]}.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    session = requests.Session()
    rows = []
    for match in fetch(session, f"matches/{competition[0]}/{competition[1]}.json"):
        rows += flatten(fetch(session, f"events/{match['match_id']}.json"))
    events = pd.DataFrame(rows)
    cache.parent.mkdir(parents=True, exist_ok=True)
    events.to_parquet(cache, index=False)
    return events
