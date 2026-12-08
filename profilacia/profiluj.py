import cProfile
import pstats

from aquascope.explore import record_quality_half
from scenar import make_record

series, flags = make_record()
record_quality_half(series, "discharge", quality=flags)  # zahriatie
profiler = cProfile.Profile()
profiler.enable()
for _ in range(10):
    record_quality_half(series, "discharge", quality=flags)
profiler.disable()
pstats.Stats(profiler).sort_stats("tottime").print_stats(8)
