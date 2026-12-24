"""Источники S1 (статистика FBref), S3 (таблица ID) и S2 (цены и профили) в зафиксированных версиях."""
import hashlib
import subprocess
from pathlib import Path

S1_REPO = "https://github.com/JaseZiv/worldfootballR_data"
S1_COMMIT = "2df143967509ff45584e261a2a033687346d654b"
S1_STATS = "data/fb_big5_advanced_season_stats"
S2_REPO = "https://github.com/salimt/football-datasets"
S2_COMMIT = "da9227e1f42baf74561324290dbf1ad2e3c00edd"
PRICES = "datalake/transfermarkt/player_market_value/player_market_value.csv"
PRICES_SHA256 = "e9e1868c883f0f40559127a407f5755c6a7f2e1ded1b4cec842d9185c4edb984"
PROFILES = "datalake/transfermarkt/player_profiles/player_profiles.csv"
MAPPING = "raw-data/fbref-tm-player-mapping/output/fbref_to_tm_mapping.csv"


def text_sha256(path: Path) -> str:
    """Контрольная сумма без учёта концов строк: на Windows git может заменить LF на CRLF."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def git(*args: str) -> None:
    subprocess.run(["git", *args], check=True)


def clone(repo: str, target: Path) -> Path:
    """Клонирует репозиторий без файлов: нужные скачаются отдельно."""
    if not target.exists():
        git("clone", "--filter=blob:none", "--no-checkout", repo, str(target))
        git("-C", str(target), "config", "filter.lfs.smudge", "")
        git("-C", str(target), "config", "filter.lfs.required", "false")
    return target


def load_sources(root: Path) -> tuple[Path, Path]:
    """Скачивает S1 и S2 в папку root и проверяет, что файл цен не изменился."""
    root.mkdir(parents=True, exist_ok=True)
    s1, s2 = clone(S1_REPO, root / "s1"), clone(S2_REPO, root / "s2")
    git("-C", str(s1), "checkout", "-q", S1_COMMIT, "--", S1_STATS, MAPPING)
    git("-C", str(s2), "checkout", "-q", S2_COMMIT, "--", PRICES, PROFILES)
    digest = text_sha256(s2 / PRICES)
    if digest != PRICES_SHA256:
        raise ValueError(f"Файл цен изменился: {digest}")
    return s1, s2
