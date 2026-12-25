"""Фото игроков из Wikimedia Commons, только со свободной лицензией.

Игрока узнаём по свойству P2446 в Wikidata: это его ID на Transfermarkt, поэтому
однофамильцы не перепутаются. Фото не скачиваются: в photos.json лежат ссылка,
автор и лицензия, а саму картинку браузер берёт с серверов Wikimedia.
"""
import html
import json
import re
import time
from pathlib import Path

import requests

from ..config import ROOT
from ..evaluation.exam import load_exam_data
from ..service.exam_map import exam_rows

OUT = Path(__file__).parent.parent / "service" / "photos.json"
AGENT = {"User-Agent": "football-research-site/1.0 (student project)"}
SPARQL = "https://query.wikidata.org/sparql"
COMMONS = "https://commons.wikimedia.org/w/api.php"
FREE = re.compile(r"^(CC0|Public domain|CC BY(-SA)? \d)", re.IGNORECASE)
WIDTH = 330  # один из стандартных размеров миниатюр Wikimedia
# Просмотрены глазами: игрока не разглядеть, в кадре несколько человек или лицо обрезается.
EXCLUDE = {
           237226, 242063, 257751, 261905, 278531, 284854, 288429, 298635, 313094, 323167,
           341278, 344072, 344576, 345458, 351955, 374040, 375881, 379168, 380598, 381967,
           386967, 387687, 392516, 401527, 405686, 412932, 435228, 450050, 453864, 453870,
           456535, 459988, 461019, 464599, 476836, 487834, 490573, 503075, 503990, 505675,
           538918, 540056, 549027, 550116, 552425, 552549, 566615, 568333, 568696, 569140,
           569383, 569388, 569663, 570466, 574385, 588426, 592975, 594991, 613393, 617018,
           622988, 628366, 652275, 668547, 678479, 698164, 715683, 720038, 737781, 743496,
           780548, 782476, 798925, 805886, 834752, 891379, 911328, 919515, 923832, 980576,
           1018938, 1110406, 1113451,
}

# Найдены в статьях Википедии и категориях Commons, отобраны глазами: ID -> (файл, кадр).
# Кадр (x, y, увеличение) нужен, когда игрок снят в полный рост: x и y это место лица в процентах.
EXTRA = {
    568333: ("Adam Obert.jpg", None),  # Adam Obert
    569140: ("Lassine Sinayoko (cropped).jpg", None),  # Lassine Sinayoko
    743496: ("Kevin Danois (cropped1).jpg", None),  # Kévin Danois
    743599: ("Emersonn 220826.jpg", (49, 25, 2.8)),  # Emersonn
    298635: ("Grigoris Kastanos (crop).jpg", (41, 13, 2.5)),  # Grigoris Kastanos
    698164: ("Freddie Potts (cropped).jpeg", None),  # Freddie Potts
    563137: ("Navarro RSO.jpg", None),  # Robert Navarro
    715683: ("Naím García 2021 (cropped).jpg", (50, 10, 2.4)),  # Naim García
    720038: ("Pablo Torre 2026.png", None),  # Pablo Torre
    278531: ("Luperto2024.png", None),  # Sebastiano Luperto
    453870: ("U19 DFB Perspektivteam, Duisburg-Wedau (cropped).jpg", None),  # Benedict Hollerbach
    919515: ("Lens - Stade Rennais (20-08-2023) 56 (cropped).jpg", None),  # Jeanuël Belocian
    344072: ("Kelvin Amian Adou (2018-04-21) 3.jpg", (52, 14, 2.8)),  # Kelvin Amian
    668547: ("Maximo Perrone (cropped).jpg", None),  # Máximo Perrone
    980576: ("Amine Salama.jpg", None),  # Amine Salama
    464599: ("Nicolas Madsen 05042025 (1).jpg", (37, 20, 2.4)),  # Nicolas Madsen
    454863: ("Andras Schäfer 2022-04-20 Fußball, Männer, DFB-Pokal, RB Leipzig - 1. FC Union Berlin 1DX 8289 by Stepro (cropped).jpg", None),  # András Schäfer  # noqa: E501
    503075: ("Sweden - Greece9 (cropped).jpg", None),  # Isak Hien
    569663: ("Mathias Kvistgaarden 2020.jpg", None),  # Mathias Kvistgaarden
    313094: ("RC Lens - OGC Nice (10-04-2022) 30.jpg", (54, 10, 2.2)),  # Jordan Lotomba
    588426: ("Sortie des vestiaires (cropped) (cropped).jpg", None),  # Saúl Coco
    652275: ("RC Lens - Lille OSC (08-10-2023) 17 (cropped).jpg", None),  # Hákon Arnar Haraldsson
    628366: ("Lucas Beltran.jpg", None),  # Lucas Beltrán
    450050: ("Jean‐Ricner Bellegarde 01112025 (3) (cropped).jpg", None),  # noqa: E501
    387687: ("César Montes.png", None),  # César Montes
    284854: ("Матч «Динамо» - «Барселона» 0-4. 24 ноября 2020 года — 1166798 (Carles Aleñá).jpg", (38, 11, 2.2)),  # Carles Aleñá  # noqa: E501
    261905: ("Suat Serdar.jpg", None),  # Suat Serdar
    242063: ("Vaclav Cerny 2016.jpg", (52, 11, 1.8)),  # Václav Černý
    374040: ("RC Lens - AS Nancy-Lorraine (19-01-2019) 33.jpg", (55, 14, 1.5)),  # Vincent Marchetti
    550116: ("Frosinone Calcio - Benito Stirpe - vs Genoa 14 5 2023 - Monterisi ANT 4587.jpg", (52, 12, 2.2)),  # Ilario Monterisi  # noqa: E501
}


def chunks(items: list, size: int):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def get(url: str, params: dict) -> dict:
    for attempt in range(5):
        response = requests.get(url, params=params, headers=AGENT, timeout=60)
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(5 * (attempt + 1))
            continue
        response.raise_for_status()
        time.sleep(1)  # не нагружаем бесплатный сервис
        return response.json()
    raise requests.ConnectionError(f"Не удалось получить ответ от {url}")


def find_files(tm_ids: list[int]) -> dict[int, str]:
    """ID Transfermarkt -> имя файла на Commons. Неоднозначные ID пропускаем."""
    files: dict[int, set] = {}
    items: dict[int, set] = {}
    for part in chunks(tm_ids, 200):
        values = " ".join(f'"{i}"' for i in part)
        query = f"SELECT ?id ?item ?image WHERE {{ VALUES ?id {{ {values} }} ?item wdt:P2446 ?id; wdt:P18 ?image. }}"
        for row in get(SPARQL, {"query": query, "format": "json"})["results"]["bindings"]:
            tm_id = int(row["id"]["value"])
            items.setdefault(tm_id, set()).add(row["item"]["value"])
            name = requests.utils.unquote(row["image"]["value"].rsplit("/", 1)[-1])
            files.setdefault(tm_id, set()).add(name)
    return {tm_id: sorted(names)[0] for tm_id, names in files.items() if len(items[tm_id]) == 1}


def clean(text: str) -> str:
    """Автор в Commons часто записан HTML-ссылкой: оставляем только текст."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())[:80]


def license_info(names: list[str]) -> dict[str, dict]:
    """Имя файла -> миниатюра, страница, автор и лицензия. Несвободные не берём."""
    found = {}
    for part in chunks(names, 40):
        data = get(COMMONS, {"action": "query", "format": "json", "prop": "imageinfo",
                             "titles": "|".join(f"File:{n}" for n in part),
                             "iiprop": "url|extmetadata", "iiurlwidth": WIDTH})["query"]
        renamed = {item["to"]: item["from"] for item in data.get("normalized", [])}
        for page in data["pages"].values():
            if "imageinfo" not in page:
                continue
            info, title = page["imageinfo"][0], page["title"]
            meta = info.get("extmetadata", {})
            license_name = meta.get("LicenseShortName", {}).get("value", "")
            author = clean(meta.get("Artist", {}).get("value", ""))
            if not FREE.match(license_name) or (license_name.upper().startswith("CC BY") and not author):
                continue
            found[renamed.get(title, title).removeprefix("File:")] = {
                "src": info["thumburl"].split("?")[0], "page": info["descriptionurl"],
                "author": author or "автор не указан", "license": license_name,
                "license_url": meta.get("LicenseUrl", {}).get("value", "")}
    return found


def extra_photos() -> dict[str, dict]:
    """Отобранные вручную снимки с подписями и кадром."""
    licensed = license_info(sorted(name for name, _ in EXTRA.values()))
    return {str(tm_id): licensed[name] | ({"crop": list(crop)} if crop else {})
            for tm_id, (name, crop) in EXTRA.items() if name in licensed}


def journal_ids() -> list[int]:
    """Все, у кого есть карточка на сайте: списки из журнала и кандидаты экзамена."""
    ids = {p["tm_id"] for season in exam_rows(load_exam_data()) for p in season["players"]}
    for path in (ROOT / "journal").glob("*.json"):
        ids.update(p["tm_id"] for p in json.loads(path.read_text(encoding="utf-8"))["players"])
    return sorted(ids)


def run() -> None:
    ids = journal_ids()
    files = find_files(ids)
    licensed = license_info(sorted(set(files.values())))
    photos = {str(tm_id): licensed[name] for tm_id, name in sorted(files.items())
              if name in licensed and tm_id not in EXCLUDE}
    photos |= extra_photos()
    OUT.write_text(json.dumps(photos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Игроков на сайте: {len(ids)}, фото найдено: {len(photos)}")


def add_extra() -> None:
    """Дописывает ручные снимки в photos.json, не перестраивая остальные."""
    photos = json.loads(OUT.read_text(encoding="utf-8")) | extra_photos()
    photos = dict(sorted(photos.items(), key=lambda item: int(item[0])))
    OUT.write_text(json.dumps(photos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"Всего фото: {len(photos)}")


if __name__ == "__main__":
    run()
