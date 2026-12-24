"""Модели. Все сравниваемые модели протокола: ridge-регрессия."""
import numpy as np
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler


def ridge() -> Pipeline:
    """Масштабирование и сила регуляризации подбираются только по обучающей части."""
    return make_pipeline(StandardScaler(), RidgeCV(np.logspace(0, 4, 20)))
