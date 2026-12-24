"""Тесты starscout.data.pitchapi без сети."""
import gzip
import json

import pytest
import requests

from starscout.data import pitchapi
from starscout.data.pitchapi import Client, QuotaError, build_tables, find_leagues, load_match, match_rows, read_key


class FakeResponse:
    """Поддельный ответ requests."""

    def __init__(self, status_code=200, payload=None, text=None):
        self.status_code = status_code
        self.payload = payload if payload is not None else {}
        self.text = text if text is not None else json.dumps(self.payload)
        self.headers = {}

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    """Отдаёт ответы по порядку и запоминает вызовы."""

    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.headers = {}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        if not self.responses:
            raise AssertionError("лишний запрос")
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    """Без пауз и без реального сна."""
    monkeypatch.setattr(pitchapi, "PAUSE", 0.0)
    monkeypatch.setattr(pitchapi.time, "sleep", lambda *args, **kwargs: None)


def make_client(tmp_path, responses=(), limit=10):
    """Клиент со счётчиком во временной папке."""
    return Client(counter=tmp_path / "requests.json", limit=limit, session=FakeSession(responses))


def record(league="Serie A", season="2024/2025", match_id=1) -> dict:
    """Один матч в форме, которую пишет load_match."""
    return {
        "league": league,
        "season": season,
        "match": {"id": match_id, "date": "2025-01-01",
                  "home_team": {"id": 10, "name": "Хозяева"}, "away_team": {"id": 20, "name": "Гости"}},
        "advanced": {"players": [{"player": {"id": 7, "name": "Игрок"}, "team_id": 10, "minutes_played": 90,
                                  "passing": {"key_passes": 3, "passes": 40}}]},
        "players": [{"player": {"id": 7}, "stats": [
            {"key": "general", "stats": {"goals": {"key": "goals", "stat": {"value": 1}},
                                         "touches": {"key": "touches", "stat": {"value": 55}}}}]}],
        "lineups": {"home": {"starters": [{"player_id": 7, "position_id": 9}], "subs": []},
                    "away": {"starters": [], "subs": []}},
    }


def test_get_returns_data(tmp_path):
    """get отдаёт тело ответа из поля data."""
    client = make_client(tmp_path, [FakeResponse(200, {"data": {"ok": 1}})])
    assert client.get("/x") == {"ok": 1}


def test_get_missing_returns_none(tmp_path):
    """404 значит «данных нет», это не ошибка."""
    client = make_client(tmp_path, [FakeResponse(404, {"detail": "not found"})])
    assert client.get("/x") is None


def test_get_retries_after_429(tmp_path):
    """После 429 запрос повторяется."""
    client = make_client(tmp_path, [FakeResponse(429, text="slow down"), FakeResponse(200, {"data": [1]})])
    assert client.get("/x") == [1]
    assert client.used == 2


def test_quota_by_limit(tmp_path):
    """Свой счётчик не пускает дальше лимита."""
    client = make_client(tmp_path, [FakeResponse(200, {"data": 1})], limit=1)
    assert client.get("/a") == 1
    with pytest.raises(QuotaError):
        client.get("/b")


def test_quota_by_service_text(tmp_path):
    """429 с DAILY_QUOTA_EXCEEDED сразу даёт QuotaError."""
    client = make_client(tmp_path, [FakeResponse(429, text="DAILY_QUOTA_EXCEEDED")])
    with pytest.raises(QuotaError):
        client.get("/x")


def test_counter_persisted_between_clients(tmp_path):
    """Счётчик сохраняется и читается новым клиентом в тот же день."""
    first = make_client(tmp_path, [FakeResponse(200, {"data": 1}), FakeResponse(200, {"data": 2})])
    first.get("/a")
    first.get("/b")
    saved = json.loads((tmp_path / "requests.json").read_text())
    assert list(saved.values()) == [2]
    assert make_client(tmp_path).used == 2


def test_api_key_header(tmp_path, monkeypatch):
    """Ключ уходит в заголовке только когда он есть."""
    monkeypatch.setenv("PITCHAPI_API_KEY", "secret")
    session = FakeSession()
    Client(counter=tmp_path / "c1.json", limit=5, session=session)
    assert session.headers["X-API-KEY"] == "secret"

    monkeypatch.delenv("PITCHAPI_API_KEY")
    # Настоящий .env на своём ПК читать нельзя: при падении теста ключ попал бы в вывод
    monkeypatch.setattr("starscout.data.pitchapi.read_key", lambda: "")
    plain = FakeSession()
    Client(counter=tmp_path / "c2.json", limit=5, session=plain)
    assert "X-API-KEY" not in plain.headers


def test_read_key_env_and_file(tmp_path, monkeypatch):
    """read_key читает .env, а переменная окружения важнее файла."""
    monkeypatch.delenv("PITCHAPI_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text('PITCHAPI_API_KEY="abc"\n', encoding="utf-8")
    assert read_key(env_file=env_file) == "abc"
    monkeypatch.setenv("PITCHAPI_API_KEY", "env")
    assert read_key(env_file=env_file) == "env"


def test_find_leagues_country(tmp_path):
    """Среди двух «Premier League» берётся английская."""
    leagues = {"leagues": [{"id": 1, "name": "Premier League", "country_code": "RUS"},
                           {"id": 2, "name": "Premier League", "country_code": "ENG"},
                           {"id": 3, "name": "LaLiga", "country_code": "ESP"}]}
    client = make_client(tmp_path, [FakeResponse(200, {"data": leagues})])
    assert find_leagues(client, {"Premier League": "ENG"}) == {"Premier League": 2}


def test_load_match_cached(tmp_path):
    """Матч пишется один раз, повторный вызов не идёт в сеть."""
    session = FakeSession([FakeResponse(200, {"data": {"players": []}}) for _ in range(3)])
    client = Client(counter=tmp_path / "requests.json", limit=10, session=session)
    cache = tmp_path / "cache"
    match = {"id": 5}
    load_match(client, match, "Serie A", "2024/2025", cache=cache)
    load_match(client, match, "Serie A", "2024/2025", cache=cache)
    assert len(session.calls) == 3
    files = sorted(p.name for p in cache.iterdir())
    assert files == ["5.json.gz"]
    saved = json.loads(gzip.decompress((cache / "5.json.gz").read_bytes()))
    assert saved["league"] == "Serie A" and saved["match"]["id"] == 5


def test_match_rows(tmp_path):
    """Строка «игрок × матч» собирается из блоков, статистики и состава."""
    rows = match_rows(record())
    assert len(rows) == 1
    row = rows[0]
    assert row["passing.key_passes"] == 3
    assert row["goals"] == 1
    assert row["touches"] == 55
    assert row["started"] is True
    assert row["position_id"] == 9
    assert row["team"] == "Хозяева"
    assert row["minutes"] == 90


def test_build_tables(tmp_path):
    """На каждую лигу и сезон пишется свой parquet."""
    cache = tmp_path / "cache"
    cache.mkdir()
    for item in (record(league="Serie A", season="2024/2025", match_id=1),
                 record(league="Ligue 1", season="2024/2025", match_id=2)):
        path = cache / f"{item['match']['id']}.json.gz"
        path.write_bytes(gzip.compress(json.dumps(item).encode()))
    table = build_tables(cache=cache, out=tmp_path / "out")
    assert len(table) == 2
    names = sorted(p.name for p in (tmp_path / "out").glob("*.parquet"))
    assert names == ["Ligue_1_2024-2025.parquet", "Serie_A_2024-2025.parquet"]
