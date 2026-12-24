"""Мост между источниками на искусственных таблицах."""
import numpy as np
import pandas as pd
import pytest

from starscout.analytics.bridge import COLUMNS, fbref_season, match_by_name, pitchapi_seasons, repeatability
from starscout.config import ADVANCED


def test_pitchapi_matches_are_summed_per_90():
    matches = pd.DataFrame({"player_id": ["a", "a"], "name": ["X", "X"], "minutes": [90, 90]})
    for columns in COLUMNS.values():
        for column in columns:
            matches[column] = [1.0, np.nan]
    season = pitchapi_seasons(matches).iloc[0]
    assert season.minutes == 180
    assert season.npxg == pytest.approx(0.5)
    assert season.int_blocks == pytest.approx(1.0)  # перехваты и блоки складываются


def test_ambiguous_names_are_not_matched():
    old = pd.DataFrame({"name": ["Zé Silva", "Ze Silva", "Ann Bo"], "minutes": [1, 2, 3]})
    new = pd.DataFrame({"name": ["ze silva", "Ann Bo"], "minutes": [4, 5]})
    assert match_by_name(old, new).key.tolist() == ["ann bo"]


def test_metric_with_other_definition_is_dropped():
    rng = np.random.default_rng(0)
    pairs = pd.DataFrame({"minutes_fbref": [1000] * 300, "minutes_pitchapi": [1000] * 300})
    for metric in ADVANCED:
        pairs[f"{metric}_fbref"] = rng.random(300)
        pairs[f"{metric}_pitchapi"] = pairs[f"{metric}_fbref"]
    pairs["sca_pitchapi"] = rng.random(300)
    table = repeatability(pairs).set_index("metric")
    assert not table.loc["sca", "keep"]
    assert table.drop(index="sca").keep.all()


def test_goalkeepers_are_left_out():
    """Вратари искажают сравнение: у PitchAPI у них очень много возвратов."""
    rows = pd.DataFrame({"Season_End_Year": [2025, 2025], "Player": ["a", "b"], "born": [2000, 2000],
                         "Pos": ["GK", "DF"], "Min_Playing": [900, 900],
                         **{m: [1.0, 1.0] for m in [*COLUMNS, "interceptions", "blocks"] if m != "int_blocks"}})
    assert fbref_season(rows).name.tolist() == ["b"]
