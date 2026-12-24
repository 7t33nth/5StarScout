"""5StarScout: проверка PitchAPI бесплатным ключом.

Что делает:
  1. Показывает, какие лиги и сезоны есть в каталоге (в том числе платные).
  2. По каждой нужной лиге и двум бесплатным сезонам берёт несколько матчей
     и считает, есть ли статистика игроков, продвинутые метрики и xT.
  3. Сохраняет ответы в папку pitchapi_check и пишет отчёт report.md.

Запуск:
  pip install requests
  python check_pitchapi.py          (на своём компьютере)
  python check_pitchapi.py --cloud  (в облачной среде)

Ключ берётся из файла .env (строка PITCHAPI_API_KEY=...). Если его нет, скрипт спросит сам.
В отчёт и файлы ключ не попадает.
Уйдёт примерно 600 запросов из 15 000 бесплатных на день.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import requests

BASE = os.environ.get("PITCHAPI_BASE_URL", "https://api.pitchapi.dev").rstrip("/") + "/v1"
PAUSE = 0.12  # секунд между запросами: меньше 600 в минуту

# Название в каталоге -> допустимые коды страны (формат кода в документации не указан)
TARGETS = {
    "АПЛ": ("Premier League", {"ENG", "GB", "GBR", "GB-ENG", "EN"}),
    "Ла Лига": ("LaLiga", {"ESP", "ES"}),
    "Бундеслига": ("Bundesliga", {"GER", "DE", "DEU"}),
    "Серия A": ("Serie A", {"ITA", "IT"}),
    "Лига 1": ("Ligue 1", {"FRA", "FR"}),
    "Чемпионшип": ("Championship", {"ENG", "GB", "GBR", "GB-ENG", "EN"}),
    "Сегунда": ("LaLiga2", {"ESP", "ES"}),
    "Бундеслига-2": ("2. Bundesliga", {"GER", "DE", "DEU"}),
    "Серия B": ("Serie B", {"ITA", "IT"}),
    "Лига 2": ("Ligue 2", {"FRA", "FR"}),
    "Нидерланды": ("Eredivisie", {"NED", "NL", "NLD"}),
    "Португалия": ("Liga Portugal", {"POR", "PT", "PRT"}),
    "Бельгия": ("First Division A", {"BEL", "BE"}),
    "Турция": ("Super Lig", {"TUR", "TR"}),
}
FREE_SEASONS = ["2025/2026", "2026/2027"]

# Поля расширенной статистики, без которых модель v1 не собрать
NEEDED = ["minutes_played", "possession_value.xt_total", "possession_value.vaep_total",
          "passing.progressive_passes", "passing.key_passes", "passing.assists",
          "carrying.progressive_carries", "carrying.take_ons_won", "creation.sca", "creation.xag",
          "defending.tackles", "defending.interceptions", "defending.blocks", "defending.clearances",
          "defending.aerials_won"]


class Api:
    def __init__(self, key: str):
        self.s = requests.Session()
        self.s.headers.update({"Accept": "application/json"})
        if key:  # в облаке ключ добавляет сама среда, здесь его нет
            self.s.headers["X-API-KEY"] = key
        self.calls = 0

    def get(self, path: str, **params) -> tuple[object, str]:
        """Возвращает (данные, код). Код 'OK' или код ошибки API."""
        for attempt in range(5):
            time.sleep(PAUSE)
            self.calls += 1
            try:
                r = self.s.get(BASE + path, params=params, timeout=30)
            except requests.RequestException as e:
                if attempt == 4:
                    return None, f"СЕТЬ: {type(e).__name__}"
                time.sleep(2 ** attempt)
                continue
            try:
                body = r.json()
            except ValueError:
                body = {}
            if r.ok:
                return body.get("data"), "OK"
            code = (body.get("error") or {}).get("code", f"HTTP_{r.status_code}")
            if code == "DAILY_QUOTA_EXCEEDED":
                return None, code
            if r.status_code == 429 or r.status_code >= 500:
                wait = r.headers.get("Retry-After", "")
                time.sleep(min(int(wait), 60) if wait.isdigit() else 2 ** attempt)
                continue
            return None, code
        return None, code


def norm(s: str) -> str:
    table = str.maketrans("üöäçığ", "uoacig")
    return " ".join(s.lower().translate(table).split())


def find(leagues: list[dict], name: str, codes: set[str]) -> dict | None:
    same = [l for l in leagues if norm(l["name"]) == norm(name)]
    exact = [l for l in same if str(l.get("country_code", "")).upper() in codes]
    if exact:
        return exact[0]
    return same[0] if len(same) == 1 else None


def dig(d: dict, path: str):
    for part in path.split("."):
        d = d.get(part) if isinstance(d, dict) else None
    return d


def spread(items: list, n: int) -> list:
    if len(items) <= n:
        return items
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "-"


def key_from_env_file(path: str = ".env") -> str:
    f = Path(path)
    if not f.exists():
        return ""
    for line in f.read_text(encoding="utf-8-sig").splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "PITCHAPI_API_KEY":
            return value.strip().strip("\"'")
    return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--matches", type=int, default=10, help="сколько матчей брать из каждого сезона")
    ap.add_argument("--out", default="pitchapi_check")
    ap.add_argument("--cloud", action="store_true", help="ключ добавляет облачная среда (Network secrets)")
    args = ap.parse_args()
    key = "" if args.cloud else os.environ.get("PITCHAPI_API_KEY") or key_from_env_file()
    if not key and not args.cloud and not sys.stdin.isatty():
        print("Нет ключа: заполни PITCHAPI_API_KEY в файле .env")
        return 1
    if not key and not args.cloud:
        key = getpass.getpass("Вставь ключ PitchAPI и нажми Enter (его не будет видно): ")
    key = key.strip()
    if not key and not args.cloud:
        print("Ключ пустой.")
        return 1
    out = Path(args.out)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    api = Api(key)

    data, code = api.get("/leagues")
    if code != "OK":
        print("Каталог не открылся:", code)
        if code == "UNAUTHORIZED":
            print("Проверь, что ключ скопирован целиком и начинается с pk_live_")
        return 1
    leagues = data["leagues"]
    (out / "raw" / "leagues.json").write_text(json.dumps(leagues, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"В каталоге {len(leagues)} лиг.")

    catalog, rows, stat_keys, adv_null, adv_total, notes = [], [], Counter(), Counter(), 0, []
    for title, (name, codes) in TARGETS.items():
        lg = find(leagues, name, codes)
        if not lg:
            catalog.append((title, "НЕ НАЙДЕНА", ""))
            similar = [f"{l['name']} ({l.get('country_code')})" for l in leagues if norm(name) in norm(l["name"])]
            notes.append(f"{title}: точного совпадения нет, похожие: {', '.join(similar) or 'нет'}")
            continue
        seasons = sorted(lg.get("seasons") or [])
        catalog.append((title, f"{lg['name']} ({lg.get('country_code')})", ", ".join(seasons)))
        for season in FREE_SEASONS:
            found, code = api.get(f"/leagues/{lg['id']}/matches", season=season, status="played")
            if code == "DAILY_QUOTA_EXCEEDED":
                notes.append("Закончился дневной лимит, отчёт неполный.")
                break
            if code != "OK":
                rows.append((title, season, 0, 0, code, "-", "-", "-"))
                continue
            matches = (found or {}).get("matches") or []
            sample = spread(matches, args.matches)
            adv_ok = xt_ok = lines_ok = 0
            errors = Counter()
            for m in sample:
                adv, c1 = api.get(f"/matches/{m['id']}/advanced/players")
                lines, c2 = api.get(f"/matches/{m['id']}/players")
                (out / "raw" / f"{m['id']}.json").write_text(json.dumps(
                    {"league": title, "season": season, "match": m, "advanced": adv, "players": lines},
                    ensure_ascii=False), encoding="utf-8")
                players = (adv or {}).get("players") or []
                if players:
                    adv_ok += 1
                    xt_ok += any(dig(p, "possession_value.xt_total") is not None for p in players)
                    for p in players:
                        adv_total += 1
                        for f in NEEDED:
                            adv_null[f] += dig(p, f) is None
                else:
                    errors[c1 if c1 != "OK" else "пустой ответ"] += 1
                if lines:
                    lines_ok += 1
                    for p in lines:
                        for g in p.get("stats") or []:
                            for label, e in (g.get("stats") or {}).items():
                                stat_keys[(g.get("key"), e.get("key"), label, (e.get("stat") or {}).get("type"))] += 1
            n = len(sample)
            rows.append((title, season, len(matches), n, pct(adv_ok, n), pct(xt_ok, n), pct(lines_ok, n),
                         ", ".join(f"{k}: {v}" for k, v in errors.items()) or "-"))
            print(f"{title:13} {season}  матчей {len(matches):4}  расширенная {pct(adv_ok, n):>4}  xT {pct(xt_ok, n):>4}")

    md = ["# Проверка PitchAPI", "", f"Запросов потрачено: {api.calls}", "", "## Какие сезоны есть в каталоге", "",
          "| Лига | В каталоге | Сезоны |", "|---|---|---|"]
    md += [f"| {a} | {b} | {c} |" for a, b, c in catalog]
    md += ["", "## Полнота бесплатных сезонов", "",
           "| Лига | Сезон | Сыграно | Проверено | Расширенная | xT | Обычная | Ошибки |", "|---|---|---|---|---|---|---|---|"]
    md += ["| " + " | ".join(map(str, r)) + " |" for r in rows]
    md += ["", "## Нужные поля расширенной статистики", "", f"Строк игроков: {adv_total}", "", "| Поле | Пустых |", "|---|---|"]
    md += [f"| `{f}` | {pct(adv_null[f], adv_total)} |" for f in NEEDED]
    md += ["", "## Все ключи обычной статистики", "", "| Группа | Ключ | Подпись | Тип | Встретился |", "|---|---|---|---|---|"]
    md += [f"| {g} | `{k}` | {l} | {t} | {n} |" for (g, k, l, t), n in sorted(stat_keys.items(), key=lambda x: (str(x[0][0]), -x[1]))]
    if notes:
        md += ["", "## Заметки", ""] + [f"- {n}" for n in notes]
    (out / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nГотово. Отчёт: {out / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
