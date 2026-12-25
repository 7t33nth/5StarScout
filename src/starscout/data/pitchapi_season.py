"""Сезон PitchAPI в том же виде, что и S6: одна строка на игрока и клуб.

В PitchAPI нет даты рождения и ID Transfermarkt. Поэтому игрока ищем по имени среди тех,
кого Transfermarkt оценивал в этом сезоне в топ-5 лигах, и проверяем совпадение клуба.
Сомнительные случаи не принимаем: такой игрок просто не попадает в список.
"""
import pandas as pd

from .matching import normalize_name

# Название лиги в PitchAPI -> (как в S6, код турнира в S4)
LEAGUES = {"Premier League": ("Premier League", "GB1"), "LaLiga": ("La Liga", "ES1"),
           "Bundesliga": ("Bundesliga", "L1"), "Serie A": ("Serie A", "IT1"), "Ligue 1": ("Ligue 1", "FR1")}
TOP5_CODES = {code for _, code in LEAGUES.values()}
# Вторые дивизионы: кодов турнира в S4 у них нет
SECOND_LEAGUES = {"Championship": ("Championship", None), "LaLiga2": ("LaLiga 2", None),
                  "2. Bundesliga": ("2. Bundesliga", None), "Serie B": ("Serie B", None), "Ligue 2": ("Ligue 2", None)}

# Наша метрика -> колонки PitchAPI
COUNT_COLUMNS = {
    "goals": "goals", "assists": "passing.assists", "npxg": "npxg", "xag": "creation.xag",
    "key_passes": "passing.key_passes", "sca": "creation.sca", "prog_passes": "passing.progressive_passes",
    "prog_carries": "carrying.progressive_carries", "take_ons_won": "carrying.take_ons_won", "touches": "touches",
    "tackles": "defending.tackles", "interceptions": "defending.interceptions", "blocks": "defending.blocks",
    "clearances": "defending.clearances", "aerials_won": "defending.aerials_won", "recoveries": "recoveries",
}

# Номер позиции в составе PitchAPI -> позиция FBref. Сверено по игрокам, которые есть в обоих источниках.
BENCH_POSITIONS = {0: "GK", 1: "DF", 2: "MF", 3: "FW", 11: "GK"}
FORWARD_IDS = {82, 83, 87, 88, 98}
DEFENDER_IDS = {71, 79}


def position(position_id: float) -> str | None:
    if pd.isna(position_id):  # во вторых дивизионах позиция изредка не указана
        return None
    number = int(position_id)
    if number in BENCH_POSITIONS:
        return BENCH_POSITIONS[number]
    if number < 62 or number in DEFENDER_IDS:
        return "DF"
    if number >= 100 or number in FORWARD_IDS:
        return "FW"
    return "MF"


def club_rows(matches: pd.DataFrame, leagues: dict = LEAGUES) -> pd.DataFrame:
    """Сумма по матчам: игрок × клуб. По умолчанию только топ-5 лиг."""
    m = matches[matches.league.isin(leagues)].copy()
    for name, column in COUNT_COLUMNS.items():
        m[name] = m[column].fillna(0)  # пусто значит, что действия не было
    m["Comp"] = m.league.map(lambda x: leagues[x][0])
    m["Pos"] = m.position_id.map(position)
    m["started"] = m.started.astype(int)
    # позиция игрока за сезон: та, на которой он провёл больше всего минут
    main = m.groupby(["player_id", "Pos"]).minutes_basic.sum().reset_index()
    main = main.sort_values("minutes_basic").drop_duplicates("player_id", keep="last")
    out = m.groupby(["player_id", "team", "Comp"]).agg(
        Player=("name", "first"), Min_Playing=("minutes_basic", "sum"), Starts_Playing=("started", "sum"),
        **{c: (c, "sum") for c in COUNT_COLUMNS}).reset_index()
    out["Pos"] = out.player_id.map(dict(zip(main.player_id, main.Pos, strict=True)))  # пусто, если неизвестна
    out = out[out.Min_Playing > 0].rename(columns={"player_id": "pitch_id", "team": "Squad"})
    return out.reset_index(drop=True)


def _similar_names(a: str, b: str) -> bool:
    """«vinicius» и «vinicius junior», «m odegaard» и «martin odegaard»."""
    x, y = a.split(), b.split()
    if not x or not y:
        return False
    return set(x) <= set(y) or set(y) <= set(x) or (x[-1] == y[-1] and x[0][0] == y[0][0])


def match_to_transfermarkt(rows: pd.DataFrame, profiles: pd.DataFrame, recent: pd.DataFrame,
                           known: pd.DataFrame, comps: set | None = TOP5_CODES) -> pd.DataFrame:
    """Возвращает таблицу pitch_id -> player_id, method.

    profiles: player_id, player_name, date_of_birth. recent: оценки S4 за сезон (player_id, club_id, comp).
    known: имя и player_id игроков прошлых сезонов, уже сопоставленных по году рождения (из S6).
    Профили S2 неполные, поэтому имена из S6 тоже участвуют в поиске.
    comps: среди каких турниров искать; None — среди всех (для вторых дивизионов).
    """
    if comps is not None:
        recent = recent[recent.comp.isin(comps)]
    clubs = recent.groupby("player_id").club_id.agg(set)
    names = profiles.player_name.str.replace(r"\s*\(\d+\)$", "", regex=True).map(normalize_name)
    pool = pd.concat([pd.DataFrame({"player_id": profiles.player_id, "key": names}),
                      pd.DataFrame({"player_id": known.player_id, "key": known.name.map(normalize_name)})])
    pool = pool[pool.player_id.isin(clubs.index)].drop_duplicates()
    by_key = pool.groupby("key").player_id.agg(list).to_dict()
    players = rows.groupby("pitch_id").agg(name=("Player", "first"), teams=("Squad", set))
    players["key"] = players.name.map(normalize_name)
    single_name = players.key.map(players.key.value_counts()) == 1

    first = {pid: by_key[p.key][0] for pid, p in players.iterrows()
             if single_name[pid] and len(by_key.get(p.key, [])) == 1}
    # какому клубу Transfermarkt соответствует команда PitchAPI: по большинству уже найденных
    votes = pd.DataFrame([(team, club) for pid, tm in first.items() for team in players.teams[pid]
                          for club in clubs[tm]], columns=["team", "club_id"])
    team_club = votes.groupby("team").club_id.agg(lambda s: s.mode().iloc[0]).to_dict()

    exact, near = [], []
    for pid, p in players.iterrows():
        own = {team_club[t] for t in p.teams if t in team_club}
        same_club = [t for t in by_key.get(p.key, []) if clubs[t] & own]
        if single_name[pid] and len(same_club) == 1:
            exact.append((pid, same_club[0], "name_club"))
        elif not same_club:
            similar = {t for t, key in zip(pool.player_id, pool.key, strict=True)
                       if clubs[t] & own and _similar_names(p.key, key)}
            if len(similar) == 1:
                near.append((pid, similar.pop(), "club_similar_name"))
    columns = ["pitch_id", "player_id", "method"]
    out = pd.DataFrame(exact, columns=columns)
    # похожее имя не должно отнимать игрока, найденного по точному имени
    extra = pd.DataFrame(near, columns=columns)
    out = pd.concat([out, extra[~extra.player_id.isin(out.player_id)]], ignore_index=True)
    return out[~out.player_id.duplicated(keep=False)]  # один игрок TM не может быть двумя
