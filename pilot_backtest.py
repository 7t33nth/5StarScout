"""5StarScout: воспроизводимый пробный бэктест.

Что делает:
  1. Берёт архив FBref (S1), таблицу ID (S3) и историю цен Transfermarkt (S2) в зафиксированных версиях.
  2. Собирает таблицу "игрок x сезон".
  3. Проходит по сезонам вперёд во времени и сравнивает модели на одних и тех же игроках.
  4. Пишет отчёт pilot_report.md и pilot_report.json.

Запуск:
  pip install pandas numpy scikit-learn pyreadr
  python pilot_backtest.py --data data/raw

Нужен git. При первом запуске скачается около 60 МБ.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pyreadr
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# ---------- Зафиксированные версии источников ----------
S1_REPO = "https://github.com/JaseZiv/worldfootballR_data"
S1_COMMIT = "2df143967509ff45584e261a2a033687346d654b"
S2_REPO = "https://github.com/salimt/football-datasets"
S2_COMMIT = "da9227e1f42baf74561324290dbf1ad2e3c00edd"
PRICES = "datalake/transfermarkt/player_market_value/player_market_value.csv"
PRICES_SHA256 = "e9e1868c883f0f40559127a407f5755c6a7f2e1ded1b4cec842d9185c4edb984"
MAPPING = "raw-data/fbref-tm-player-mapping/output/fbref_to_tm_mapping.csv"

# ---------- Правила из RESEARCH_PROTOCOL.md ----------
SEASONS = range(2018, 2023)  # год окончания: 2018 = сезон 2017/18
CUTOFF = "07-15"             # дата решения: 15 июля после сезона
HORIZON = 2                  # лет
MAX_PRICE_AGE = 400          # дней, более старая цена считается отсутствующей
MAX_AGE = 25
MIN_MINUTES = 900
PRICE_MIN, PRICE_MAX = 5e5, 1e7
TOP_SHARE = 0.10

# Счётчики: внутри сезона складываются, затем переводятся в "на 90 минут"
COUNTS = {
    "goals": ("standard", "Gls"), "assists": ("standard", "Ast"),
    "npxg": ("standard", "npxG_Expected"), "xag": ("standard", "xAG_Expected"),
    "touches": ("possession", "Touches_Touches"), "prog_carries": ("possession", "Prog_Carries"),
    "take_ons_won": ("possession", "Succ_Dribbles"),
    "prog_passes": ("passing", "Prog"), "key_passes": ("passing", "KP"), "sca": ("gca", "SCA_SCA"),
    "tackles": ("defense", "Tkl_Tackles"), "interceptions": ("defense", "Int"),
    "blocks": ("defense", "Blocks_Blocks"), "clearances": ("defense", "Clr"),
    "aerials_won": ("misc", "Won_Aerial"), "recoveries": ("misc", "Recov"),
}
BASIC = ["goals", "assists"]
# Набор v1 состоит только из метрик, которые есть и в FBref, и в PitchAPI.
# Перехваты и блоки сложены: PitchAPI относит заблокированные передачи к перехватам, FBref к блокам.
ADVANCED = ["npxg", "xag", "key_passes", "sca", "prog_passes", "prog_carries", "take_ons_won", "touches",
            "tackles", "int_blocks", "clearances", "recoveries", "aerials_won"]
METRICS = BASIC + ADVANCED


# ---------- Загрузка ----------
def clone(repo: str, commit: str, target: Path) -> Path:
    if not target.exists():
        subprocess.run(["git", "clone", "--filter=blob:none", "--no-checkout", repo, str(target)], check=True)
        subprocess.run(["git", "-C", str(target), "config", "filter.lfs.smudge", ""], check=True)
        subprocess.run(["git", "-C", str(target), "config", "filter.lfs.required", "false"], check=True)
    return target


def load_sources(root: Path) -> tuple[Path, Path]:
    s1, s2 = clone(S1_REPO, S1_COMMIT, root / "s1"), clone(S2_REPO, S2_COMMIT, root / "s2")
    subprocess.run(["git", "-C", str(s1), "checkout", "-q", S1_COMMIT, "--",
                    "data/fb_big5_advanced_season_stats", MAPPING], check=True)
    subprocess.run(["git", "-C", str(s2), "checkout", "-q", S2_COMMIT, "--", PRICES], check=True)
    # На Windows git может заменить LF на CRLF, поэтому концы строк перед сверкой выравниваем
    digest = hashlib.sha256((s2 / PRICES).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert digest == PRICES_SHA256, f"Файл цен изменился: {digest}"
    return s1, s2


# ---------- Таблица игрок x сезон ----------
def build_player_seasons(s1: Path) -> pd.DataFrame:
    read = lambda name: pyreadr.read_r(str(s1 / f"data/fb_big5_advanced_season_stats/big5_{name}.rds"))[None]
    key = ["Season_End_Year", "Squad", "Url"]
    base = read("player_standard")
    df = base[base.Season_End_Year.isin(SEASONS)][
        key + ["Player", "Pos", "Age", "Comp", "Min_Playing", "Starts_Playing"]].copy()
    assert not df.duplicated(key).any(), "Дубли игрок-сезон-клуб"
    for table in {t for t, _ in COUNTS.values()}:
        cols = {src: name for name, (t, src) in COUNTS.items() if t == table}
        part = read(f"player_{table}")[key + list(cols)].rename(columns=cols).drop_duplicates(key)
        df = df.merge(part, on=key, how="left", validate="one_to_one")
    # Владение: доля касаний команды относительно среднего по лиге (корреляция с владением 0,97).
    # Считается из строк игроков, поэтому работает для любого источника.
    team = df.groupby(["Season_End_Year", "Comp", "Squad"])[["touches", "Min_Playing"]].sum()
    per_match = team.touches / (team.Min_Playing / 990)
    share = (per_match / per_match.groupby(level=[0, 1]).transform("mean")).rename("touch_share")
    df = df.join(share, on=["Season_End_Year", "Comp", "Squad"])
    df["fbref_id"] = df.Url.str.extract(r"players/([0-9a-f]{8})")[0]
    df = df[df.fbref_id.notna() & (df.Min_Playing > 0)]
    df["age"] = pd.to_numeric(df.Age.astype(str).str[:2], errors="coerce")
    df["share_x_min"] = df.touch_share * df.Min_Playing
    # Несколько клубов за сезон: счётчики складываем, долю касаний взвешиваем по минутам,
    # клуб, лигу и позицию берём там, где сыграно больше минут.
    df = df.sort_values("Min_Playing", ascending=False)
    out = df.groupby(["Season_End_Year", "fbref_id"]).agg(
        name=("Player", "first"), pos=("Pos", "first"), club=("Squad", "first"), league=("Comp", "first"),
        clubs=("Squad", "nunique"), age=("age", "first"), minutes=("Min_Playing", "sum"),
        starts=("Starts_Playing", "sum"), share_x_min=("share_x_min", "sum"),
        **{c: (c, "sum") for c in COUNTS}).reset_index()
    out = out.rename(columns={"Season_End_Year": "season"})
    out["season"] = out.season.astype(int)
    out["touch_share"] = out.share_x_min / out.minutes
    out["pos"] = out.pos.str[:2]
    out = out[out.pos.isin(["DF", "MF", "FW"])]  # без вратарей и строк без позиции
    for c in COUNTS:
        out[c] = out[c] / out.minutes * 90
    out["int_blocks"] = out.interceptions + out.blocks
    return out.drop(columns="share_x_min")


def add_prices(df: pd.DataFrame, s1: Path, s2: Path) -> pd.DataFrame:
    m = pd.read_csv(s1 / MAPPING, encoding="latin1")
    m["fbref_id"] = m.UrlFBref.str.extract(r"players/([0-9a-f]{8})")[0]
    m["player_id"] = pd.to_numeric(m.UrlTmarkt.str.extract(r"spieler/(\d+)")[0])
    df = df.merge(m.dropna(subset=["fbref_id", "player_id"]).drop_duplicates("fbref_id")[["fbref_id", "player_id"]],
                  on="fbref_id", how="left", validate="many_to_one")
    df = df[df.player_id.notna()].reset_index(drop=True)
    df["player_id"] = df.player_id.astype("int64")
    p = pd.read_csv(s2 / PRICES)
    p["price_date"] = pd.to_datetime(p.date_unix).astype("datetime64[ns]")
    p = p[p.value > 0].sort_values("price_date")
    for name, shift in (("prev", -1), ("now", 0), ("1y", 1), ("2y", 2), ("3y", 3)):
        q = pd.DataFrame({"player_id": df.player_id, "row": df.index,
                          "cutoff": pd.to_datetime((df.season + shift).astype(str) + "-" + CUTOFF).astype("datetime64[ns]")})
        r = pd.merge_asof(q.sort_values("cutoff"), p[["player_id", "price_date", "value"]],
                          left_on="cutoff", right_on="price_date", by="player_id",
                          tolerance=pd.Timedelta(days=MAX_PRICE_AGE)).set_index("row")
        df[f"price_{name}"], df[f"date_{name}"] = r.value, r.price_date
    return df


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["log_price"] = np.log(df.price_now)
    df["price_growth"] = np.log(df.price_now / df.price_prev).fillna(0)
    df["no_prev_price"] = df.price_prev.isna().astype(float)
    club = df.groupby(["season", "club"]).price_now.median().rename("club_price")
    df["club_price"] = np.log(df.join(club, on=["season", "club"]).club_price)
    # z-оценка внутри позиции и ТОГО ЖЕ сезона: данные других сезонов не используются
    regular = df[df.minutes >= 600].groupby(["season", "pos"])[METRICS]
    mean, std = regular.mean(), regular.std()
    idx = pd.MultiIndex.from_frame(df[["season", "pos"]])
    for c in METRICS:
        df[f"z_{c}"] = ((df[c].values - mean[c].reindex(idx).values) / std[c].reindex(idx).values).clip(-3, 3)
    dummies = pd.get_dummies(df[["pos", "league"]], dtype=float)
    return pd.concat([df, dummies], axis=1)


def feature_sets(df: pd.DataFrame) -> dict[str, list[str]]:
    who = ["age"] + [c for c in df if c.startswith(("pos_", "league_"))]
    price = who + ["log_price"]
    trend = price + ["price_growth", "no_prev_price"]
    basic = trend + ["minutes", "starts"] + [f"z_{c}" for c in BASIC]
    full = basic + [f"z_{c}" for c in ADVANCED] + ["touch_share", "club_price"]
    return {"возраст+лига+цена": price, "главный бейзлайн (+рост цены)": trend,
            "+ минуты, голы, ассисты": basic, "полная модель v1": full}


# ---------- Бэктест ----------
def model():
    return make_pipeline(StandardScaler(), RidgeCV(np.logspace(0, 4, 20)))


def walk_forward(df: pd.DataFrame, sets: dict[str, list[str]], horizon: int = HORIZON,
                 min_minutes: int = MIN_MINUTES) -> tuple[pd.DataFrame, list[dict]]:
    fut, fut_date = f"price_{horizon}y", f"date_{horizon}y"
    d = df[df[fut].notna() & df.price_now.notna()].copy()
    d["y"] = np.log(d[fut] / d.price_now)
    train_pool = d[(d.age <= MAX_AGE) & (d.minutes >= min(600, min_minutes)) & d.price_now.between(3e5, 2e7)]
    cand = d[(d.age <= MAX_AGE) & (d.minutes >= min_minutes) & d.price_now.between(PRICE_MIN, PRICE_MAX)]
    preds, folds = [], []
    for t in range(min(SEASONS) + horizon, max(SEASONS) + 1):
        cutoff = pd.Timestamp(f"{t}-{CUTOFF}")
        # Главное правило: цель обучающего примера была известна строго до даты решения
        train = train_pool[(train_pool.season + horizon <= t) & (train_pool[fut_date] < cutoff)].copy()
        test = cand[cand.season == t].copy()
        assert train[fut_date].max() < cutoff and train.season.max() < t
        train["y"] -= train.groupby("season").y.transform("median")
        for name, cols in sets.items():
            test[name] = model().fit(train[cols], train.y).predict(test[cols])
        folds.append({"test_season": f"{t-1}/{t % 100:02d}", "prediction_cutoff": str(cutoff.date()),
                      "train_seasons": [f"{s-1}/{s % 100:02d}" for s in sorted(train.season.unique())],
                      "train_rows": len(train), "train_max_label_date": str(train[fut_date].max().date()),
                      "candidates": len(test)})
        preds.append(test.assign(growth=test[fut] / test.price_now, future=test[fut]))
    return pd.concat(preds, ignore_index=True), folds


def spearman(a: pd.Series, b: pd.Series) -> float:
    return float(a.rank().corr(b.rank()))


def top(g: pd.DataFrame, col: str) -> pd.DataFrame:
    return g.nlargest(max(1, round(len(g) * TOP_SHARE)), col)


def season_metrics(pred: pd.DataFrame, names: list[str]) -> pd.DataFrame:
    rows = []
    for t, g in pred.groupby("season"):
        rows.append({"season": t, "model": "все кандидаты", "n": len(g), "sum_ratio": g.future.sum() / g.price_now.sum(),
                     "median": g.growth.median(), "doubled": (g.growth >= 2).mean(), "declined": (g.growth < 1).mean()})
        for m in names:
            k = top(g, m)
            gain = (k.future - k.price_now).sort_values(ascending=False)
            rest = k.drop(index=gain.index[0])
            rows.append({"season": t, "model": m, "n": len(k), "spearman": spearman(g[m], g.y),
                         "sum_ratio": k.future.sum() / k.price_now.sum(), "median": k.growth.median(),
                         "doubled": (k.growth >= 2).mean(), "declined": (k.growth < 1).mean(),
                         "sum_ratio_wo_best": rest.future.sum() / rest.price_now.sum()})
    return pd.DataFrame(rows)


def mean_ic(pred: pd.DataFrame, col: str) -> float:
    return float(np.mean([spearman(g[col], g.y) for _, g in pred.groupby("season")]))


def paired_bootstrap(pred: pd.DataFrame, a: str, b: str, by: str, n: int = 1000, seed: int = 1) -> dict:
    """Разница средних сезонных корреляций. Пересэмплируем целиком игроков или клубы."""
    rng = np.random.default_rng(seed)
    groups = {k: v.to_numpy() for k, v in pred.groupby(by).groups.items()}
    keys = np.array(list(groups), dtype=object)
    diffs = []
    for _ in range(n):
        s = pred.loc[np.concatenate([groups[k] for k in rng.choice(keys, len(keys))])]
        diffs.append(mean_ic(s, a) - mean_ic(s, b))
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return {"diff": mean_ic(pred, a) - mean_ic(pred, b), "lo": float(lo), "hi": float(hi),
            "share_positive": float(np.mean(np.array(diffs) > 0))}


def pair_accuracy(pred: pd.DataFrame, col: str) -> float:
    """Из двух случайных кандидатов сезона: как часто модель верно назовёт того, кто вырастет сильнее."""
    good = total = 0
    for _, g in pred.groupby("season"):
        s, y = np.sign(np.subtract.outer(g[col].values, g[col].values)), np.sign(np.subtract.outer(g.y.values, g.y.values))
        mask = np.triu(y != 0, 1)
        good, total = good + (s[mask] == y[mask]).sum(), total + mask.sum()
    return float(good / total)


def build(root: Path) -> pd.DataFrame:
    s1, s2 = load_sources(root)
    return add_features(add_prices(build_player_seasons(s1), s1, s2))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/raw")
    ap.add_argument("--out", default=".")
    args = ap.parse_args()
    root, out = Path(args.data), Path(args.out)
    root.mkdir(parents=True, exist_ok=True)
    df = build(root)
    sets = feature_sets(df)
    pred, folds = walk_forward(df, sets)
    names = list(sets)
    base, full = names[1], names[-1]
    table = season_metrics(pred, names)
    report = {"sources": {"S1": S1_COMMIT, "S2": S2_COMMIT, "prices_sha256": PRICES_SHA256},
              "folds": folds, "features": sets[full],
              "mean_spearman": {m: round(mean_ic(pred, m), 3) for m in names},
              "pair_accuracy": {m: round(pair_accuracy(pred, m), 3) for m in names},
              "full_vs_baseline_by_player": paired_bootstrap(pred, full, base, "player_id"),
              "full_vs_baseline_by_club": paired_bootstrap(pred, full, base, "club"),
              "by_season": table.round(3).to_dict("records")}
    (out / "pilot_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    lines = ["# Отчёт пробного бэктеста", "", "## Разбиение по датам", "",
             "| Тест | Дата решения | Обучение | Последняя цель в обучении | Кандидатов |", "|---|---|---|---|---|"]
    lines += [f"| {f['test_season']} | {f['prediction_cutoff']} | {', '.join(f['train_seasons'])} | "
              f"{f['train_max_label_date']} | {f['candidates']} |" for f in folds]
    lines += ["", "## Результаты по сезонам", "",
              "| Сезон | Модель | Порядок | Топ-10%: сумма | без лучшего | медиана | вдвое | подешевели |",
              "|---|---|---|---|---|---|---|---|"]
    fmt = lambda v, s: "" if pd.isna(v) else format(v, s)
    lines += [f"| {int(r.season)-1}/{int(r.season)%100:02d} | {r.model} | {fmt(r.spearman, '.2f')} | ×{r.sum_ratio:.2f} | "
              f"{fmt(r.sum_ratio_wo_best, '.2f')} | ×{r['median']:.2f} | {r.doubled:.0%} | {r.declined:.0%} |"
              for _, r in table.iterrows()]
    b = report["full_vs_baseline_by_player"]
    lines += ["", f"Полная модель против главного бейзлайна: {b['diff']:+.3f} (95% интервал {b['lo']:+.3f}…{b['hi']:+.3f}, "
              "бутстрэп по игрокам, всего три сезона)."]
    (out / "pilot_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
