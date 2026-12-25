"""Собирает сайт из записей журнала и локальных данных."""
import json
import subprocess
from pathlib import Path

from ..analytics.bridge import read_pitchapi
from ..config import ROOT
from ..dataset import build_full
from ..evaluation.exam import load_exam_data
from .exam_map import exam_rows
from .explain import how_data
from .forecast import LIVE_SEASON, live_rows, s6_missing, with_live_season
from .maps import season_maps
from .record import PUBLIC
from .roles import add_roles, load_positions
from .second import not_found as second_lost
from .second import read_second, second_table
from .site import SITE, build_site


def publish_site(out: Path = SITE) -> Path:
    history = build_full()[0]
    df, missing = with_live_season(history)
    # xT в PitchAPI свой для каждого матча: складываем и переносим на ID Transfermarkt
    live = live_rows(history)[0]
    rows = live.dropna(subset=["player_id"]).drop_duplicates("pitch_id")
    second, second_pairs = second_table(history)
    pairs = dict(zip(rows.pitch_id, rows.player_id, strict=True))
    xt = read_pitchapi().groupby("player_id")["possession_value.xt_total"].sum()
    threat = xt.set_axis(xt.index.map(pairs))
    threat = threat[threat.index.notna()]
    # у вторых дивизионов свои суммы xT: игрок мог сменить лигу посреди сезона
    second_xt = read_second().groupby("player_id")["possession_value.xt_total"].sum()
    second_threat = second_xt.set_axis(second_xt.index.map(second_pairs))
    second_threat = second_threat[second_threat.index.notna()]
    entries = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(PUBLIC.glob("*.json"))]
    sums = (PUBLIC / "SHA256SUMS").read_text(encoding="utf-8").split()
    commit = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%H", "--", "journal"],
                            capture_output=True, text=True, check=True).stdout.strip()
    report = json.loads((ROOT / "reports" / "exam.json").read_text(encoding="utf-8"))
    not_found = {2025: s6_missing(history, 2025), LIVE_SEASON: int((missing.minutes >= 900).sum())}
    listed = {p["tm_id"] for e in entries if e["cutoff"].startswith(str(LIVE_SEASON)) for p in e["players"]}
    # у вторых дивизионов свои пары: второе соответствие не должно затирать основное
    maps = season_maps(second_pairs | pairs, listed)
    positions = load_positions()  # роли нужны только для картинок: прогнозы уже записаны в журнале
    df, second = add_roles(df, positions), add_roles(second, positions)
    past = exam_rows(load_exam_data())
    entry = json.loads((PUBLIC / "2025-26.json").read_text(encoding="utf-8"))
    how = how_data(df, live, entry, LIVE_SEASON)
    return build_site(df, entries, report, dict(zip(sums[1::2], sums[::2], strict=True)), threat,
                      commit, not_found, out, second, second_lost(second), second_threat, maps, LIVE_SEASON, past, how)
