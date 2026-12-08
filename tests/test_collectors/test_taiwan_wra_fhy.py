"""Tests for the WRA 防災資訊網 (FHY) real-time collector, with test doubles in place of the HTTP API.

Three kinds of double stand in for ``CachedHTTPClient``, so no test reaches fhy.wra.gov.tw:

* a **stub** (``_StubClient``) only answers ``get_json`` with a canned payload;
* a **mock** (``unittest.mock.Mock``) records its calls, so a test can verify which endpoint was asked;
* a **fake** (``_FakeFhyApi``) is a small working stand-in for the API: it serves one payload per path and,
  like the real server, fails on a path it does not know.

Time is stubbed the same way where the collector falls back to "now".
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from aquascope.collectors.taiwan_wra_fhy import TaiwanWRAFhyCollector
from aquascope.schemas.water_data import DataSource, WaterQualitySample

# One record shaped like the API's RealTimeInfo answer for a water-level station.
WATER_RECORD = {
    "StationIdentifier": "1140H041",
    "StationName": "Taipei Bridge",
    "WaterLevel": "2.35",
    "Latitude": "25.0636",
    "Longitude": "121.5079",
    "RecordTime": "2026-11-20T10:00:00",
}


class _StubClient:
    """Stub: answers every ``get_json`` with the same canned payload and does nothing else."""

    def __init__(self, payload):
        self.payload = payload

    def get_json(self, path, params=None):
        return self.payload


class _FakeFhyApi:
    """Fake: an in-memory FHY API. Serves one payload per path; an unknown path fails as the real server would."""

    def __init__(self, routes: dict[str, object]):
        self.routes = routes
        self.requested: list[str] = []

    def get_json(self, path, params=None):
        self.requested.append(path)
        if path not in self.routes:
            raise LookupError(f"404 Not Found: {path}")
        return self.routes[path]


def test_an_unknown_data_type_is_rejected_before_any_request():
    client = Mock()
    with pytest.raises(ValueError, match="data_type must be one of"):
        TaiwanWRAFhyCollector(data_type="temperature", client=client)
    client.get_json.assert_not_called()


@pytest.mark.parametrize(("data_type", "path"), [
    ("water", "v1/Water/RealTimeInfo"),
    ("rainfall", "v1/Rainfall/RealTimeInfo"),
    ("flow", "v1/Flow/RealTimeInfo"),
])
def test_fetch_raw_asks_the_endpoint_of_its_data_type(data_type, path):
    """Mock: verifies the collector calls the right real-time endpoint, exactly once."""
    client = Mock()
    client.get_json.return_value = []
    TaiwanWRAFhyCollector(data_type=data_type, client=client).fetch_raw()
    client.get_json.assert_called_once_with(path)


@pytest.mark.parametrize("payload", [
    [WATER_RECORD],
    {"Data": [WATER_RECORD]},
    {"data": [WATER_RECORD]},
    {"records": [WATER_RECORD]},
])
def test_fetch_raw_unwraps_every_response_shape(payload):
    """Stub: the API answers a bare list or a list wrapped under Data / data / records."""
    collector = TaiwanWRAFhyCollector(client=_StubClient(payload))
    assert collector.fetch_raw() == [WATER_RECORD]


def test_fetch_raw_returns_nothing_for_an_answer_without_records():
    assert TaiwanWRAFhyCollector(client=_StubClient({"Message": "ok"})).fetch_raw() == []


def test_normalise_turns_a_water_level_record_into_a_sample():
    collector = TaiwanWRAFhyCollector(client=_StubClient([]))
    [sample] = collector.normalise([WATER_RECORD])
    assert isinstance(sample, WaterQualitySample)
    assert sample.source == DataSource.TAIWAN_WRA_FHY
    assert (sample.station_id, sample.station_name) == ("1140H041", "Taipei Bridge")
    assert (sample.parameter, sample.value, sample.unit) == ("WaterLevel", 2.35, "m")
    assert sample.location is not None
    assert (sample.location.latitude, sample.location.longitude) == (25.0636, 121.5079)
    assert sample.sample_datetime == datetime(2026, 11, 20, 10, 0)


def test_normalise_skips_missing_and_unreadable_values():
    collector = TaiwanWRAFhyCollector(client=_StubClient([]))
    unusable = [
        {**WATER_RECORD, "WaterLevel": value} for value in ("", "-", "--", "ND", "  ", None, "broken")
    ] + [
        {**WATER_RECORD, "RecordTime": "yesterday"},  # a time that does not parse
        {**WATER_RECORD, "Latitude": "north"},  # a coordinate that does not parse
    ]
    assert collector.normalise(unusable) == []
    # the good record still goes through when it sits among bad ones
    assert len(collector.normalise([*unusable, WATER_RECORD])) == 1


def test_normalise_reads_the_alternative_field_names():
    collector = TaiwanWRAFhyCollector(data_type="rainfall", client=_StubClient([]))
    records = [
        {"StationNo": "C0A9", "stationName": "Zhongli", "rainfall": "12.5", "ObservationTime": "2026-11-20T09:00:00"},
        {"ID": "C0B1", "Value": "3", "DateTime": "2026-11-20T08:00:00", "lat": "24.9", "lon": "121.2"},
        {"value": "0.5", "time": "2026-11-20T07:00:00"},
    ]
    samples = collector.normalise(records)
    assert [s.station_id for s in samples] == ["C0A9", "C0B1", "unknown"]
    assert [s.value for s in samples] == [12.5, 3.0, 0.5]
    assert {(s.parameter, s.unit) for s in samples} == {("Rainfall", "mm")}
    assert samples[0].station_name == "Zhongli" and samples[0].location is None
    assert samples[1].location is not None and samples[1].location.latitude == 24.9


def test_a_record_with_only_one_coordinate_has_no_location():
    collector = TaiwanWRAFhyCollector(client=_StubClient([]))
    record = {**WATER_RECORD}
    del record["Longitude"]
    [sample] = collector.normalise([record])
    assert sample.location is None


def test_a_record_without_a_time_is_stamped_with_now():
    """Stub of the clock: the collector falls back to ``datetime.utcnow()``, so a fixed "now" is swapped in."""
    fixed_now = datetime(2026, 11, 24, 1, 30)

    class _FrozenClock(datetime):
        @classmethod
        def utcnow(cls):
            return fixed_now

    record = {k: v for k, v in WATER_RECORD.items() if k != "RecordTime"}
    with patch("aquascope.collectors.taiwan_wra_fhy.datetime", _FrozenClock):
        [sample] = TaiwanWRAFhyCollector(client=_StubClient([])).normalise([record])
    assert sample.sample_datetime == fixed_now


def test_collect_end_to_end_against_a_fake_api():
    """Fake: one in-memory API serves both endpoints; collect() fetches and normalises through it."""
    api = _FakeFhyApi({
        "v1/Flow/RealTimeInfo": {"Data": [
            {"StationIdentifier": "1140H066", "Discharge": "845.2", "RecordTime": "2026-11-20T10:00:00"},
            {"StationIdentifier": "1140H067", "Discharge": "--", "RecordTime": "2026-11-20T10:00:00"},
        ]},
        "v1/Rainfall/RealTimeInfo": [
            {"StationIdentifier": "C0A9", "Rainfall": "7.0", "RecordTime": "2026-11-20T10:00:00"},
        ],
    })
    flow = TaiwanWRAFhyCollector(data_type="flow", client=api).collect()
    rain = TaiwanWRAFhyCollector(data_type="rainfall", client=api).collect()
    assert [(s.station_id, s.value, s.unit) for s in flow] == [("1140H066", 845.2, "cms")]
    assert [(s.station_id, s.value, s.unit) for s in rain] == [("C0A9", 7.0, "mm")]
    assert api.requested == ["v1/Flow/RealTimeInfo", "v1/Rainfall/RealTimeInfo"]
    # the fake fails like the real server on a path it does not serve: the water endpoint is not set up here
    with pytest.raises(LookupError, match="404"):
        TaiwanWRAFhyCollector(data_type="water", client=api).collect()
