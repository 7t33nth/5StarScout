import pandas as pd

from starscout.evaluation.top_list import relegated


def test_relegated_marks_club_missing_next_season():
    df = pd.DataFrame({"season": [2020, 2020, 2021], "league": ["L"] * 3, "club": ["A", "B", "A"]})
    assert relegated(df).tolist() == [0.0, 1.0, 0.0]
