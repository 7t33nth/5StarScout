"""Аналоги, процентили и xT на маленьких искусственных таблицах."""
import numpy as np
import pandas as pd
import pytest

from starscout.analytics.radar import AXES, percentiles
from starscout.analytics.similar import Z_COLUMNS, similar_players
from starscout.analytics.xt import NX, NY, added_threat, cell, fit_grid
from starscout.data.statsbomb import flatten


def players() -> pd.DataFrame:
    """Игрок 2 играет в том же стиле, что и 1, но вдвое активнее; игрок 3 почти такой же по уровню."""
    base = np.zeros(len(Z_COLUMNS))
    base[:2] = [1.0, 0.5]
    close = base.copy()
    close[2] = 0.2
    vectors = {1: base, 2: base * 2, 3: close, 4: -base, 5: base}
    rows = [{"player_id": i, "name": f"p{i}", "season": 2023 if i == 5 else 2021, "club": "c", "pos": "MF",
             "minutes": 1000, **dict(zip(Z_COLUMNS, v, strict=True)), **{a: float(i) for a in AXES}}
            for i, v in vectors.items()]
    return pd.DataFrame(rows)


def test_style_ignores_scale():
    assert similar_players(players(), 1, 2021, "style", n=1).player_id.tolist() == [2]


def test_scale_prefers_close_level():
    assert similar_players(players(), 1, 2021, "scale", n=1).player_id.tolist() == [3]


def test_later_seasons_are_not_used():
    assert 5 not in similar_players(players(), 1, 2021, n=10).player_id.tolist()


def test_unknown_player_and_kind():
    with pytest.raises(ValueError):
        similar_players(players(), 99, 2021)
    with pytest.raises(ValueError):
        similar_players(players(), 1, 2021, kind="other")


def test_percentiles():
    assert set(percentiles(players(), 4, 2021)) == {75}
    assert set(percentiles(players(), 1, 2021)) == {0}


def event(kind, x, end_x, success=True, goal=False):
    return {"kind": kind, "player": "a", "x": x, "y": 40, "end_x": end_x, "end_y": 40,
            "success": success, "goal": goal}


def test_cell_bounds():
    assert cell([0], [0])[0] == 0
    assert cell([120], [80])[0] == NX * NY - 1


def test_xt_grows_towards_goal():
    events = pd.DataFrame([event("pass", 10, 110), event("pass", 10, 110, success=False),
                           event("shot", 110, 120, goal=True), event("shot", 110, 120)])
    grid = fit_grid(events)
    near, far = grid.ravel()[cell([110], [40])[0]], grid.ravel()[cell([10], [40])[0]]
    assert near == pytest.approx(0.5)   # половина ударов — голы
    assert far == pytest.approx(0.25)   # половина передач доходит до опасной клетки
    moves = added_threat(events, grid)
    assert moves.xt.tolist() == pytest.approx([0.25])


def test_flatten_skips_set_pieces_and_penalties():
    pass_event = {"type": {"name": "Pass"}, "location": [1, 2], "pass": {"end_location": [3, 4]}}
    corner = {"type": {"name": "Pass"}, "location": [1, 2],
              "pass": {"end_location": [3, 4], "type": {"name": "Corner"}}}
    penalty = {"type": {"name": "Shot"}, "location": [1, 2],
               "shot": {"end_location": [3, 4], "type": {"name": "Penalty"}, "outcome": {"name": "Goal"}}}
    assert [r["kind"] for r in flatten([pass_event, corner, penalty])] == ["pass"]
