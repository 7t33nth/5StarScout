"""Предохранитель экзамена.

Пока не поставлен тег protocol-frozen, нельзя считать ничего, что связывает игроков
сезонов 2022/23 и 2023/24 с их будущей ценой. Тег ставит только автор проекта.
"""
import subprocess
from collections.abc import Iterable
from pathlib import Path

from .config import EXAM_SEASONS, ROOT

FREEZE_TAG = "protocol-frozen"


class ExamLockedError(RuntimeError):
    """Попытка заглянуть в экзамен раньше времени."""


def protocol_frozen(repo: Path = ROOT) -> bool:
    """Есть ли тег protocol-frozen. Если git недоступен, считаем, что тега нет."""
    try:
        done = subprocess.run(["git", "-C", str(repo), "tag", "--list", FREEZE_TAG],
                              capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return done.stdout.strip() == FREEZE_TAG


def check_test_seasons(seasons: Iterable[int], repo: Path = ROOT) -> None:
    """Останавливает работу, если среди тестовых сезонов есть экзаменационные, а тега нет."""
    locked = sorted(set(seasons) & set(EXAM_SEASONS))
    if locked and not protocol_frozen(repo):
        raise ExamLockedError(f"Сезоны {locked} закрыты до тега {FREEZE_TAG}")
