"""xT (expected threat): насколько действие с мячом приближает команду к голу.

Поле 120 x 80 (координаты StatsBomb, атака слева направо) делится на клетки. Ценность клетки:
  xT = P(удар) * P(гол | удар) + P(перемещение) * сумма P(попасть в клетку j) * xT[j]
Формулу решаем повторными подстановками.
"""
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.pyplot import subplots
from mplsoccer import Pitch

NX, NY = 16, 12
LENGTH, WIDTH = 120, 80


def cell(x: pd.Series, y: pd.Series) -> np.ndarray:
    """Номер клетки от 0 до NX*NY-1."""
    ix = np.clip((np.asarray(x) / LENGTH * NX).astype(int), 0, NX - 1)
    iy = np.clip((np.asarray(y) / WIDTH * NY).astype(int), 0, NY - 1)
    return iy * NX + ix


def fit_grid(events: pd.DataFrame, iterations: int = 20) -> np.ndarray:
    """events: kind (pass, carry, shot), x, y, end_x, end_y, success, goal. Возвращает массив NY x NX."""
    n = NX * NY
    start = cell(events.x, events.y)
    is_shot = (events.kind == "shot").to_numpy()
    total = np.bincount(start, minlength=n).astype(float)
    shots = np.bincount(start[is_shot], minlength=n).astype(float)
    goals = np.bincount(start[is_shot & events.goal.to_numpy(bool)], minlength=n).astype(float)
    moved = ~is_shot & events.success.to_numpy(bool)
    transitions = np.zeros((n, n))
    np.add.at(transitions, (start[moved], cell(events.end_x[moved], events.end_y[moved])), 1)

    def share(part: np.ndarray, whole: np.ndarray) -> np.ndarray:
        return np.divide(part, whole, out=np.zeros_like(part), where=whole > 0)

    scoring = share(shots, total) * share(goals, shots)
    # неудачные передачи входят в знаменатель: потерянный мяч ничего не стоит
    move = np.divide(transitions, total[:, None], out=np.zeros_like(transitions), where=total[:, None] > 0)
    xt = np.zeros(n)
    for _ in range(iterations):
        xt = scoring + move @ xt
    return xt.reshape(NY, NX)


def added_threat(events: pd.DataFrame, grid: np.ndarray) -> pd.DataFrame:
    """Удачные передачи и ведения с колонкой xt: ценность конца минус ценность начала."""
    moves = events[(events.kind != "shot") & events.success.astype(bool)].copy()
    values = grid.ravel()
    moves["xt"] = values[cell(moves.end_x, moves.end_y)] - values[cell(moves.x, moves.y)]
    return moves


def threat_map(moves: pd.DataFrame, player: str) -> Figure:
    """Две карты игрока: откуда он доставляет мяч и куда. Учитываются только действия вперёд по угрозе."""
    own = moves[(moves.player == player) & (moves.xt > 0)]
    pitch = Pitch(pitch_type="statsbomb", line_color="#8a8984", pitch_color="#fcfcfb")
    fig, axes = subplots(1, 2, figsize=(12, 4.6), facecolor="#fcfcfb")
    for ax, (x, y, title) in zip(axes, [("x", "y", "Откуда"), ("end_x", "end_y", "Куда")], strict=True):
        pitch.draw(ax=ax)
        stats = pitch.bin_statistic(own[x], own[y], values=own.xt, statistic="sum", bins=(NX, NY))
        mesh = pitch.heatmap(stats, ax=ax, cmap="Blues", alpha=0.85, edgecolor="#fcfcfb", linewidth=1)
        ax.set_title(f"{title} (атака слева направо)", fontsize=10)
        fig.colorbar(mesh, ax=ax, shrink=0.75, label="добавленная угроза, xT")
    fig.suptitle(f"{player}: карта угрозы. Данные: StatsBomb Open Data", fontsize=12)
    return fig
