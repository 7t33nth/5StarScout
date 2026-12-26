"""Сайт: списки из журнала, карточки игроков, итоги экзамена и объяснения.

Публикуем только свои расчёты: место в списке, процентили, похожих игроков и диапазон оценки,
плюс картинки по игрокам из списков: удары и зоны на поле (DATA.md, §2).
Точные оценки и исходные таблицы на сайт не попадают.
"""
import json
import shutil
from datetime import date
from pathlib import Path

import pandas as pd

from ..analytics.radar import percentiles
from ..analytics.similar import similar_players
from ..config import MIN_MINUTES, PRICE_MAX, ROOT, TOP_SHARE
from ..evaluation.backtest import season_label

SITE = ROOT / "site"
WEB = Path(__file__).parent / "web"
PHOTOS = Path(__file__).parent / "photos.json"  # собирает data/photos.py
REPO = "https://github.com/7t33nth/5StarScout"
BANDS = [(5e5, 1e6, "€0,5–1 млн"), (1e6, 2e6, "€1–2 млн"), (2e6, 5e6, "€2–5 млн"), (5e6, 1e7, "€5–10 млн")]


def price_band(value: float) -> str:
    for low, high, label in BANDS:
        if low <= value < high or value == high == PRICE_MAX:
            return label
    return "вне диапазона"


def threat_percentiles(df: pd.DataFrame, threat: pd.Series, season: int) -> pd.Series:
    """Процентиль xT на 90 минут внутри позиции (и роли, если она известна). threat: player_id -> сумма xT."""
    peers = df[(df.season == season) & (df.minutes >= MIN_MINUTES)]
    per90 = (peers.player_id.map(threat) / peers.minutes * 90).set_axis(peers.player_id)
    group = peers.pos + peers.role.fillna("") if "role" in peers else peers.pos
    ranks = per90.groupby(group.to_numpy()).rank(pct=True)
    return (ranks * 100).round()


def card(df: pd.DataFrame, player_id: int, season: int) -> dict:
    analogues = similar_players(df, player_id, season, "style")
    return {"stats": percentiles(df, player_id, season).astype(int).to_dict(),
            "similar": [{"tm_id": int(r.player_id), "name": r["name"], "club": r.club,
                         "season": season_label(r.season), "score": round(float(r.score), 2)}
                        for _, r in analogues.iterrows()]}


def season_data(entry: dict, df: pd.DataFrame, season: int, threat: pd.Series | None) -> dict:
    """Одна запись журнала плюс карточки. Оценка и балл модели на сайт не нужны."""
    xt = None if threat is None else threat_percentiles(df, threat, season)
    top = round(len(entry["players"]) * TOP_SHARE)
    roles = {}
    if "role" in df:
        roles = df[(df.season == season) & df.role.notna()].set_index("player_id").role.to_dict()
    players = []
    keys = ["rank", "tm_id", "name", "club", "league", "pos", "age", "price_band"]
    if entry.get("experiment"):
        keys.append("price_date")  # во вторых дивизионах оценки бывают старыми
    for p in entry["players"]:
        item = {key: p[key] for key in keys}
        item |= card(df, p["tm_id"], season)
        item["role"] = roles.get(p["tm_id"])
        if xt is not None and p["tm_id"] in xt.index and pd.notna(xt[p["tm_id"]]):
            item["xt"] = int(xt[p["tm_id"]])
        players.append(item)
    keys = ("season", "cutoff", "check_date", "model_version", "git_commit")
    extra = {"made_on": entry["made_at"][:10], "top": top, "players": players,
             "experiment": bool(entry.get("experiment"))}
    return {key: entry[key] for key in keys} | extra


def past_data(rows: list[dict], df: pd.DataFrame) -> list[dict]:
    """Экзаменационные сезоны для карты: такие же карточки, вместо точной цены диапазон."""
    seasons = []
    for entry in rows:
        season = int(entry["cutoff"][:4])
        roles = {}
        if "role" in df:
            roles = df[(df.season == season) & df.role.notna()].set_index("player_id").role.to_dict()
        players = []
        for p in entry["players"]:
            item = {key: value for key, value in p.items() if key != "price"}
            item |= card(df, p["tm_id"], season)
            item |= {"price_band": price_band(p["price"]), "role": roles.get(p["tm_id"])}
            players.append(item)
        seasons.append(entry | {"past": True, "experiment": False, "players": players})
    return seasons


def exam_data(report: dict) -> list[dict]:
    """Из отчёта экзамена берём только сводные числа, без игроков."""
    base, full = "главный бейзлайн (+рост цены)", "полная модель v1"
    top = {(r["season"], r["model"]): r for r in report["top"]}
    return [{"season": season, "base": values[base], "model": values[full],
             "base_top": top[int(season[:4]) + 1, base], "model_top": top[int(season[:4]) + 1, full],
             "all_top": top[int(season[:4]) + 1, "все кандидаты"]}
            for season, values in report["spearman"].items()]


def build_site(df: pd.DataFrame, entries: list[dict], report: dict, checksums: dict[str, str],
               threat: pd.Series | None = None, journal_commit: str = "main", not_found: dict | None = None,
               out: Path = SITE, second: pd.DataFrame | None = None, second_not_found: int | None = None,
               second_threat: pd.Series | None = None, maps: dict | None = None, maps_year: int = 2026,
               exam_rows: list[dict] | None = None, how: dict | None = None) -> Path:
    """entries — записи журнала; threat — xT за сезон 2025/26 по player_id.

    second — таблица вторых дивизионов: карточки экспериментального списка сравнивают внутри неё.
    """
    seasons = []
    # сначала основные списки от новых к старым, эксперимент в конце
    order = sorted(entries, key=lambda e: e["cutoff"], reverse=True)
    for entry in sorted(order, key=lambda e: bool(e.get("experiment"))):
        season = int(entry["cutoff"][:4])
        experiment = bool(entry.get("experiment"))
        table = second if experiment else df
        xt = second_threat if experiment else threat if season == 2026 else None
        data = season_data(entry, table, season, xt)
        name = f"{entry['season'].replace('/', '-')}{'-second' if experiment else ''}.json"
        data["file"] = f"{REPO}/blob/{journal_commit}/journal/{name}"
        data["sha256"] = checksums[name]
        data["not_found"] = second_not_found if experiment else (not_found or {}).get(season)
        seasons.append(data)
    past = past_data(exam_rows or [], df)
    listed = {str(p["tm_id"]) for s in seasons + past for p in s["players"]}
    photos = json.loads(PHOTOS.read_text(encoding="utf-8")) if PHOTOS.exists() else {}
    payload = {"seasons": seasons, "past": past, "exam": exam_data(report), "built": str(date.today()), "repo": REPO,
               "photos": {k: v for k, v in photos.items() if k in listed},
               "maps": maps or {}, "maps_year": maps_year, "how": how}
    out.mkdir(parents=True, exist_ok=True)
    (out / "en").mkdir(exist_ok=True)
    for name in ("index.html", "en/index.html", "style.css", "charts.js", "app.js"):
        shutil.copyfile(WEB / name, out / name)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str).replace("</", "<\\/")
    (out / "data.js").write_text(f"window.DATA={text};\n", encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return out
