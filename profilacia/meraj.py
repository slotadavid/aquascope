import statistics
import timeit

import numpy as np
import pandas as pd

from aquascope.analysis.changepoint import pettitt_test
from aquascope.explore import record_quality_half
from scenar import make_record

series, flags = make_record()
rng = np.random.default_rng(1)


def annual(n: int) -> pd.Series:
    x = np.r_[rng.normal(50, 5, n // 2), rng.normal(56, 5, n - n // 2)]
    return pd.Series(x, index=pd.date_range("1883", periods=n, freq="YS"))


def median_ms(fn, number: int, repeat: int = 7) -> float:
    fn()  # zahriatie (importy, cache)
    runs = timeit.repeat(fn, number=number, repeat=repeat)
    return statistics.median(runs) / number * 1000


for n in (50, 100, 143):
    data = annual(n)
    print(f"pettitt_test, n = {n:3d} rokov:        {median_ms(lambda: pettitt_test(data), number=20):10.3f} ms")
print(f"record_quality_half, 143 rokov denne: {median_ms(lambda: record_quality_half(series, 'discharge', quality=flags), number=3):10.3f} ms")
