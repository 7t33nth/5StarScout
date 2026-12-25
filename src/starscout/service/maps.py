"""Удары и зоны на поле за сезон: складывает матчи PitchAPI для игроков из списков.

На сайт идут только сложенные данные по игрокам из списков, не исходные таблицы.
"""
import gzip
import json
from pathlib import Path

from ..data.pitchapi_maps import CACHE

LENGTH, WIDTH = 16, 12  # клетки тепловой карты PitchAPI


def season_maps(pairs: dict[str, int], wanted: set[int], cache: Path = CACHE) -> dict[int, dict]:
    """pairs: ID игрока PitchAPI -> ID Transfermarkt, wanted: кто есть в списках.

    Возвращает tm_id -> {"m": матчей, "h": 192 клетки, "s": удары [x, y, xG в сотых, гол]}.
    Автоголы в удары не считаются.
    """
    out: dict[int, dict] = {}

    def player(pitch_id: str) -> dict | None:
        tm_id = pairs.get(pitch_id)
        if tm_id not in wanted:
            return None
        return out.setdefault(int(tm_id), {"m": 0, "h": [0] * (LENGTH * WIDTH), "s": []})

    for path in sorted(cache.glob("*.json.gz")):
        record = json.loads(gzip.decompress(path.read_bytes()))
        for entry in (record.get("heatmaps") or {}).get("players") or []:
            if item := player(entry["player"]["id"]):
                item["m"] += 1
                for x, y, actions in entry["cells"]:
                    item["h"][x * WIDTH + y] += actions
        for period in (record.get("shots") or {}).get("periods") or []:
            if "Shootout" in period.get("period", ""):
                continue  # послематчевые пенальти не часть игры
            for shot in period["shots"]:
                item = player(shot["player"]["id"])
                if item is None or shot.get("is_own_goal"):
                    continue
                item["s"].append([round(shot["x"], 1), round(shot["y"], 1),
                                  round((shot.get("expected_goals") or 0) * 100),
                                  int(shot.get("event_type") == "Goal")])
    return out
