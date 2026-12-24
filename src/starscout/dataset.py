"""Сборка таблицы для модели из источников разработки."""
from pathlib import Path

import pandas as pd

from .config import RAW
from .data.player_seasons import build_player_seasons
from .data.prices import add_prices
from .data.sources import load_sources
from .features.build import add_features


def build(root: Path = RAW) -> pd.DataFrame:
    s1, s2 = load_sources(root)
    return add_features(add_prices(build_player_seasons(s1), s1, s2))
