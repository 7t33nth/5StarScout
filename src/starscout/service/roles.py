"""Роли внутри позиции для сайта: центральный или фланговый, опорный или атакующий.

Берутся из профиля Transfermarkt (S2), это нынешняя точная позиция игрока, а не позиция того сезона.
В модель роли не идут: она знает только три позиции (защитник, полузащитник, нападающий).
"""
import pandas as pd

from ..config import RAW
from ..data.sources import PROFILES, load_sources

WIDE = ("Left-Back", "Right-Back", "Left Winger", "Right Winger", "Left Midfield", "Right Midfield")
CENTRE_DF = ("Centre-Back", "Sweeper", "Defensive Midfield", "Central Midfield")
CENTRE_FW = ("Centre-Forward", "Second Striker", "Central Midfield", "Defensive Midfield", "Centre-Back")


def role(pos: str, detailed: str | None) -> str | None:
    """pos из статистики сезона (DF, MF, FW) и позиция Transfermarkt вида «Defender - Left-Back».

    DF и FW: "c" центральный, "w" фланговый. MF: "d" опорный, "c" центральный,
    "a" атакующий или фланговый. None, если точной позиции нет.
    """
    if not isinstance(detailed, str) or " - " not in detailed:
        return None
    name = detailed.split(" - ", 1)[1]
    if pos == "MF":
        if name in ("Defensive Midfield", "Centre-Back", "Sweeper"):
            return "d"
        return "c" if name == "Central Midfield" else "a"
    if pos == "DF":
        return "w" if name in WIDE else "c" if name in CENTRE_DF else None
    return "c" if name in CENTRE_FW else "w"


def load_positions() -> dict[int, str]:
    """ID Transfermarkt -> точная позиция из профиля."""
    profiles = pd.read_csv(load_sources(RAW)[1] / PROFILES, usecols=["player_id", "position"])
    return profiles.drop_duplicates("player_id").set_index("player_id").position.dropna().to_dict()


def add_roles(df: pd.DataFrame, positions: dict[int, str]) -> pd.DataFrame:
    """Колонка role: с ней перцентили считаются среди игроков своей роли."""
    return df.assign(role=[role(pos, positions.get(i)) for pos, i in zip(df.pos, df.player_id, strict=True)])
