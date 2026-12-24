"""Правила из RESEARCH_PROTOCOL.md и общие настройки."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # папка репозитория
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

SEASONS = range(2018, 2023)  # сезоны разработки, год окончания: 2018 = сезон 2017/18
EXAM_SEASONS = (2023, 2024)  # 2022/23 и 2023/24 закрыты до тега protocol-frozen
CUTOFF = "07-15"             # дата решения: 15 июля после сезона
HORIZON = 2                  # лет
MAX_PRICE_AGE = 400          # дней, более старая цена считается отсутствующей
MAX_AGE = 25
MIN_MINUTES = 900
PRICE_MIN, PRICE_MAX = 5e5, 1e7
TOP_SHARE = 0.10

BASIC = ["goals", "assists"]
# Набор v1: только метрики, которые есть и в FBref, и в PitchAPI.
# Перехваты и блоки сложены: PitchAPI относит заблокированные передачи к перехватам, FBref к блокам.
ADVANCED = ["npxg", "xag", "key_passes", "sca", "prog_passes", "prog_carries", "take_ons_won", "touches",
            "tackles", "int_blocks", "clearances", "recoveries", "aerials_won"]
METRICS = BASIC + ADVANCED
