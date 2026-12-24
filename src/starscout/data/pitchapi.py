"""Загрузка PitchAPI: статистика игроков по матчам.

Ответы каждого матча лежат в data/raw/pitchapi, поэтому после обрыва загрузка продолжается с места остановки.
Сжатые таблицы пишутся в pitchapi_data/. Это данные, в git они не попадают.
В облаке ключ добавляет сама среда, на своём ПК он читается из переменной PITCHAPI_API_KEY или файла .env.
"""
import gzip
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import requests

from ..config import RAW, ROOT

BASE = "https://api.pitchapi.dev/v1"
CACHE = RAW / "pitchapi"
OUT = ROOT / "pitchapi_data"
PAUSE = 0.12            # секунд между запросами: не больше 500 в минуту при лимите 600
DAILY_LIMIT = 12_000    # лимит сервиса 15 000, оставляем запас
ENDPOINTS = {"advanced": "advanced/players", "players": "players", "lineups": "lineups"}

TOP5 = {"Premier League": "ENG", "LaLiga": "ESP", "Bundesliga": "GER", "Serie A": "ITA", "Ligue 1": "FRA"}
SECOND = {"Championship": "ENG", "LaLiga2": "ESP", "2. Bundesliga": "GER", "Serie B": "ITA", "Ligue 2": "FRA"}
COUNTRY_CODES = {"ENG": {"ENG", "GB", "GBR", "GB-ENG", "EN"}, "ESP": {"ESP", "ES"}, "GER": {"GER", "DE", "DEU"},
                 "ITA": {"ITA", "IT"}, "FRA": {"FRA", "FR"}}


class QuotaError(RuntimeError):
    """Кончился дневной лимит запросов."""


def read_key(env_file: Path = ROOT / ".env") -> str:
    if key := os.environ.get("PITCHAPI_API_KEY"):
        return key.strip()
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "PITCHAPI_API_KEY":
                return value.strip().strip("\"'")
    return ""


class Client:
    """Запросы с паузой, повторами и счётчиком за день."""

    def __init__(self, counter: Path = CACHE / "requests.json", limit: int = DAILY_LIMIT, session=None):
        self.session = session or requests.Session()
        if key := read_key():
            self.session.headers["X-API-KEY"] = key
        self.counter, self.limit = counter, limit
        self.lock, self.next_time = threading.Lock(), 0.0
        self.today = datetime.now(UTC).date().isoformat()
        used = json.loads(counter.read_text()) if counter.exists() else {}
        self.used = used.get(self.today, 0)

    def _wait_turn(self) -> None:
        with self.lock:
            if self.used >= self.limit:
                raise QuotaError(f"Потрачено {self.used} запросов за день, продолжи завтра")
            self.used += 1
            self.counter.parent.mkdir(parents=True, exist_ok=True)
            self.counter.write_text(json.dumps({self.today: self.used}))
            delay = max(0.0, self.next_time - time.monotonic())
            self.next_time = max(self.next_time, time.monotonic()) + PAUSE
        time.sleep(delay)

    def get(self, path: str, **params) -> dict | None:
        """Поле data из ответа. None, если у сервиса таких данных нет (404)."""
        for attempt in range(5):
            self._wait_turn()
            try:
                response = self.session.get(f"{BASE}{path}", params=params, timeout=30)
            except requests.RequestException:
                time.sleep(2 ** attempt)
                continue
            if response.status_code == 404:
                return None
            if response.status_code == 429 or response.status_code >= 500:
                if "DAILY_QUOTA_EXCEEDED" in response.text:
                    raise QuotaError("Сервис сообщил, что дневной лимит кончился")
                wait = response.headers.get("Retry-After", "")
                time.sleep(min(int(wait), 60) if wait.isdigit() else 2 ** attempt)
                continue
            response.raise_for_status()
            return response.json().get("data")
        raise requests.ConnectionError(f"Не удалось получить {path} за 5 попыток")


def find_leagues(client: Client, targets: dict[str, str]) -> dict[str, str]:
    """Название лиги -> ID в каталоге. Страна проверяется: «Premier League» есть не только в Англии."""
    leagues = client.get("/leagues")["leagues"]
    found = {}
    for name, country in targets.items():
        same = [x for x in leagues if x["name"].lower() == name.lower()
                and str(x.get("country_code", "")).upper() in COUNTRY_CODES[country]]
        if len(same) != 1:
            raise ValueError(f"Лига {name} ({country}): найдено {len(same)}")
        found[name] = same[0]["id"]
    return found


def load_match(client: Client, match: dict, league: str, season: str, cache: Path = CACHE) -> None:
    """Скачивает один матч, если его ещё нет в кэше."""
    path = cache / f"{match['id']}.json.gz"
    if path.exists():
        return
    record = {"league": league, "season": season, "match": match}
    for name, endpoint in ENDPOINTS.items():
        record[name] = client.get(f"/matches/{match['id']}/{endpoint}")
    cache.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(gzip.compress(json.dumps(record, ensure_ascii=False).encode()))
    temporary.replace(path)  # файл появляется только целиком


def download(season: str, targets: dict[str, str], client: Client | None = None, workers: int = 4) -> None:
    client = client or Client()
    for league, league_id in find_leagues(client, targets).items():
        found = client.get(f"/leagues/{league_id}/matches", season=season, status="played")
        matches = (found or {}).get("matches") or []
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(lambda m, lg=league: load_match(client, m, lg, season), matches))
        print(f"{league} {season}: матчей {len(matches)}, запросов за день {client.used}", flush=True)


# ---------- Из ответов в таблицу «игрок × матч» ----------
ADVANCED_BLOCKS = ["possession_value", "passing", "carrying", "creation", "defending"]
BASIC_STATS = {"goals": "goals", "touches": "touches", "recoveries": "recoveries",
               "expected_goals_non_penalty": "npxg", "expected_assists": "xa", "minutes_played": "minutes_basic"}


def basic_values(player: dict) -> dict:
    values = {}
    for group in player.get("stats") or []:
        for entry in (group.get("stats") or {}).values():
            if entry.get("key") in BASIC_STATS:
                values[BASIC_STATS[entry["key"]]] = (entry.get("stat") or {}).get("value")
    return values


def lineup_values(lineups: dict | None) -> dict[str, dict]:
    """player_id -> вышел ли в старте и номер позиции."""
    result = {}
    for side in ("home", "away"):
        team = (lineups or {}).get(side) or {}
        for group, players in team.items():
            if not isinstance(players, list):
                continue
            for p in players:
                if isinstance(p, dict) and "player_id" in p:
                    result[p["player_id"]] = {"started": group == "starters", "position_id": p.get("position_id")}
    return result


def match_rows(record: dict) -> list[dict]:
    basic = {p["player"]["id"]: basic_values(p) for p in record.get("players") or []}
    lineup = lineup_values(record.get("lineups"))
    teams = {record["match"][side]["id"]: record["match"][side]["name"] for side in ("home_team", "away_team")}
    rows = []
    for p in (record.get("advanced") or {}).get("players") or []:
        pid = p["player"]["id"]
        row = {"league": record["league"], "season": record["season"], "match_id": record["match"]["id"],
               "date": record["match"]["date"], "player_id": pid, "name": p["player"]["name"],
               "team_id": p["team_id"], "team": teams.get(p["team_id"]), "minutes": p["minutes_played"]}
        for block in ADVANCED_BLOCKS:
            for key, value in (p.get(block) or {}).items():
                if not isinstance(value, dict):
                    row[f"{block}.{key}"] = value
        rows.append(row | basic.get(pid, {}) | lineup.get(pid, {}))
    return rows


def build_tables(cache: Path = CACHE, out: Path = OUT) -> pd.DataFrame:
    """Пишет по одному сжатому файлу на лигу и сезон."""
    rows = []
    for path in sorted(cache.glob("*.json.gz")):
        rows += match_rows(json.loads(gzip.decompress(path.read_bytes())))
    table = pd.DataFrame(rows)
    out.mkdir(parents=True, exist_ok=True)
    for (league, season), part in table.groupby(["league", "season"]):
        name = f"{league}_{season}".replace(" ", "_").replace("/", "-").replace(".", "")
        part.to_parquet(out / f"{name}.parquet", index=False, compression="zstd")
    return table


def run(season: str = "2025/2026") -> None:
    """Сначала топ-5, затем вторые дивизионы. При нехватке лимита сохраняет то, что успел."""
    client = Client()
    try:
        download(season, TOP5, client)
        download(season, SECOND, client)
    except QuotaError as error:
        print(error)
    table = build_tables()
    print(f"Строк «игрок × матч»: {len(table)}, матчей: {table.match_id.nunique()}")
