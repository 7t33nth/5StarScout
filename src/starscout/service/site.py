"""Статический демо-сайт на сезоне разработки: список, карточки, аналоги, журнал, «Как это работает».

Публикуем только свои расчёты: место в списке, процентили, аналоги и диапазон оценки (DATA.md, §2).
"""
import hashlib
import html
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import pandas as pd

from ..analytics.radar import radar
from ..analytics.similar import similar_players
from ..config import CUTOFF, MAX_AGE, MIN_MINUTES, PRICE_MAX, PRICE_MIN, ROOT
from ..evaluation.backtest import season_label, walk_forward
from ..features.build import feature_sets
from . import journal

SITE = ROOT / "site"
DEMO_SEASON = 2022
POSITIONS = {"DF": "защитник", "MF": "полузащитник", "FW": "нападающий"}
BANDS = [(5e5, 1e6, "€0,5–1 млн"), (1e6, 2e6, "€1–2 млн"), (2e6, 5e6, "€2–5 млн"), (5e6, 1e7, "€5–10 млн")]

STYLE = """
:root{--bg:#fcfcfb;--ink:#14140f;--muted:#5c5b56;--line:#e2e1db;--accent:#1f5fae;--warn:#8a3b12;--warnbg:#fdebdc}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,sans-serif}
.demo{background:var(--warnbg);color:var(--warn);padding:10px 16px;text-align:center;font-weight:600}
main{max-width:860px;margin:0 auto;padding:16px}nav a{margin-right:18px}a{color:var(--accent)}
h1{font-size:1.7rem;line-height:1.2}h2{font-size:1.15rem;margin-top:2rem}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line)}th{color:var(--muted);font-weight:500}
.scroll{overflow-x:auto}img{max-width:100%;height:auto}.muted{color:var(--muted)}
"""


def price_band(value: float) -> str:
    for low, high, label in BANDS:
        if low <= value < high or value == high == PRICE_MAX:
            return label
    return "вне диапазона"


def page(title: str, body: str, depth: int = 0) -> str:
    root = "../" * depth
    links = "".join(f'<a href="{root}{href}">{text}</a>' for href, text in
                    (("index.html", "Список"), ("journal.html", "Журнал"), ("how.html", "Как это работает")))
    return (f'<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>'
            f'<style>{STYLE}</style></head><body><div class="demo">ДЕМО: прошлый сезон {season_label(DEMO_SEASON)}, '
            f'не действующий прогноз</div><main><nav>{links}</nav><h1>{html.escape(title)}</h1>{body}</main>'
            f'</body></html>')


def table(header: list[str], rows: list[list[str]]) -> str:
    head = "".join(f"<th>{h}</th>" for h in header)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def ranked_list(df: pd.DataFrame, season: int = DEMO_SEASON) -> pd.DataFrame:
    """Кандидаты сезона по прогнозу полной модели."""
    full = list(feature_sets(df).values())[-1]
    pred, _ = walk_forward(df, {"score": full}, test_seasons=[season])
    pred = pred.sort_values("score", ascending=False).reset_index(drop=True)
    return pred.assign(rank=range(1, len(pred) + 1))


def git_commit() -> str:
    done = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return done.stdout.strip() or "неизвестен"


def journal_rows(ranked: pd.DataFrame, season: int) -> pd.DataFrame:
    data = pd.util.hash_pandas_object(ranked[["player_id", "score"]], index=False).to_numpy().tobytes()
    return pd.DataFrame({
        "made_at": datetime.now(UTC).isoformat(timespec="seconds"), "cutoff": f"{season}-{CUTOFF}",
        "model_version": "demo-ridge-v1", "git_commit": git_commit(), "data_sha256": hashlib.sha256(data).hexdigest(),
        "player_id": ranked.player_id, "score": ranked.score, "rank": ranked["rank"], "price_used": ranked.price_now,
        "price_date": ranked.date_now.dt.strftime("%Y-%m-%d"), "price_is_estimated": 0})


def player_page(df: pd.DataFrame, row, total: int, out: Path) -> str:
    figure = radar(df, row.player_id, row.season)
    figure.savefig(out / "img" / f"{row.player_id}.png", dpi=110, facecolor=figure.get_facecolor())
    plt.close(figure)
    link = f"https://www.transfermarkt.com/-/profil/spieler/{row.player_id}"
    body = (f"<p>{POSITIONS[row.pos]}, {html.escape(row.club)}, возраст {row.age:.0f}, "
            f"{row.minutes:.0f} минут.<br>Место в списке кандидатов на рост оценки: <b>{row.rank} из {total}</b>.<br>"
            f'Оценка на дату решения: {price_band(row.price_now)} (<a href="{link}">профиль Transfermarkt</a>).</p>'
            f'<h2>Профиль игры</h2><img src="../img/{row.player_id}.png" alt="Радар процентилей">')
    for kind, title, note in (("style", "Похожи по стилю", "чем ближе к 1, тем ближе рисунок игры"),
                              ("scale", "Похожи по объёму", "чем ближе к 0, тем ближе уровень показателей")):
        found = similar_players(df, row.player_id, row.season, kind)
        rows = [[html.escape(r.name_), season_label(r.season), html.escape(r.club), f"{r.score:.2f}"]
                for r in found.rename(columns={"name": "name_"}).itertuples()]
        body += f'<h2>{title}</h2><p class="muted">{note}</p>' + table(["Игрок", "Сезон", "Клуб", "Сходство"], rows)
    return page(row.name_, body, depth=1)


def how_page() -> str:
    body = """
<p>Модель отвечает на один вопрос: чья оценка на Transfermarkt вырастет за два года сильнее, чем у других.</p>
<h2>Что она видит</h2><p>Возраст, позицию, лигу, оценку и её рост за год, минуты и игровые показатели
на 90 минут. Всё известно на 15 июля после сезона.</p>
<h2>Насколько ей можно верить</h2><p>На трёх прошлых сезонах порядок модели совпадает с жизнью слабо, но лучше,
чем без игровой статистики: корреляция 0,318 против 0,249 (1 означало бы идеальный порядок).</p>
<h2>Чего она не умеет</h2><ul><li>Не называет будущую цену и не говорит, кого покупать.</li>
<li>В верхних 10% списка доля подорожавших вдвое такая же, как без статистики.</li>
<li>Оценка Transfermarkt — это мнение сообщества, а не сумма сделки.</li></ul>
<h2>Источники</h2><p>Статистика FBref и история оценок Transfermarkt из открытых выгрузок.</p>"""
    return page("Как это работает", body)


def build_site(df: pd.DataFrame, out: Path = SITE, cards: int = 25) -> Path:
    """df — таблица из dataset.parquet. Берутся только сезоны не позже демо-сезона."""
    matplotlib.use("Agg")
    df = df[df.season <= DEMO_SEASON].reset_index(drop=True)
    ranked = ranked_list(df)
    for folder in ("player", "img"):
        (out / folder).mkdir(parents=True, exist_ok=True)
    rows = []
    for row in ranked.head(cards).rename(columns={"name": "name_"}).itertuples():
        (out / "player" / f"{row.player_id}.html").write_text(player_page(df, row, len(ranked), out), "utf-8")
        rows.append([str(row.rank), f'<a href="player/{row.player_id}.html">{html.escape(row.name_)}</a>',
                     POSITIONS[row.pos], html.escape(row.club), f"{row.age:.0f}", price_band(row.price_now)])
    intro = (f"<p>Первые {len(rows)} из {len(ranked)} игроков: до {MAX_AGE} лет, от {MIN_MINUTES} минут, "
             f"оценка €{PRICE_MIN / 1e6:.1f}–{PRICE_MAX / 1e6:.0f} млн.</p>").replace("0.5", "0,5")
    header = ["№", "Игрок", "Позиция", "Клуб", "Возраст", "Оценка"]
    (out / "index.html").write_text(page("Кандидаты на рост оценки", intro + table(header, rows)), "utf-8")

    database = out / "journal.sqlite"
    database.unlink(missing_ok=True)  # демо-журнал строится заново, настоящий так не пересоздаётся
    connection = journal.connect(database)
    journal.add_predictions(connection, journal_rows(ranked, DEMO_SEASON))
    entries = journal.read(connection).head(cards)
    connection.close()
    names = ranked.set_index("player_id")["name"]
    log = table(["Место", "Игрок", "Дата решения", "Модель", "Проверка"],
                [[str(e["rank"]), html.escape(names[e.player_id]), e.cutoff, e.model_version,
                  f"{e.cutoff[:4]}+2: сезон разработки, здесь не показываем"] for _, e in entries.iterrows()])
    note = "<p>Настоящий журнал только пополняется: записанный прогноз нельзя изменить или удалить.</p>"
    (out / "journal.html").write_text(page("Журнал прогнозов", note + log), "utf-8")
    (out / "how.html").write_text(how_page(), "utf-8")
    return out
