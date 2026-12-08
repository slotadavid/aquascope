import numpy as np
import pandas as pd


def make_record(years: int = 143, seed: int = 7) -> tuple[pd.Series, pd.Series]:
    rng = np.random.default_rng(seed)
    index = pd.date_range("1883-01-01", periods=int(years * 365.25), freq="D")
    values = 50 + 20 * np.sin(np.arange(len(index)) * 2 * np.pi / 365.25) + rng.gamma(2.0, 5.0, len(index))
    values[len(values) // 2:] += 8.0  # posun v strede záznamu, nech má Pettitt čo nájsť
    s = pd.Series(values, index=index)
    s.iloc[20000:20174] = np.nan  # 174-dňová medzera
    s.iloc[rng.choice(len(s), 300, replace=False)] = np.nan
    flags = pd.Series(rng.choice(["approved", "provisional", "suspect"], len(s), p=[0.9, 0.08, 0.02]), index=index)
    return s, flags
