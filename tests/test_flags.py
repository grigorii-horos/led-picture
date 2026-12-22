"""tools/flags.py: the animations' values without Home Assistant."""
from datetime import datetime, timezone

import pytest

from conftest import load_tool

flags = load_tool("flags")
BERLIN = (52.52, 13.40)
UTC = timezone.utc


def calm():
    return {"weather_code": 0, "precipitation": 0.0, "wind_speed_10m": 2.0}


def test_noon_in_summer_is_day():
    f = flags.compute(*BERLIN, datetime(2026, 6, 21, 11, 0, tzinfo=UTC), calm())
    assert f["time"] == "day" and f["season"] == "summer"


def test_midnight_in_winter_is_night():
    f = flags.compute(*BERLIN, datetime(2026, 12, 21, 22, 0, tzinfo=UTC), calm())
    assert f["time"] == "night" and f["season"] == "winter"


def test_morning_and_evening_by_the_sun():
    # sunrise in Berlin 2026-03-20 ~ 05:05 UTC, sunset ~ 17:20 UTC
    assert flags.compute(*BERLIN, datetime(2026, 3, 20, 5, 30, tzinfo=UTC), calm())["time"] == "morning"
    assert flags.compute(*BERLIN, datetime(2026, 3, 20, 17, 10, tzinfo=UTC), calm())["time"] == "evening"


def test_southern_hemisphere_season():
    assert flags.compute(-33.9, 151.2, datetime(2026, 12, 21, 3, 0, tzinfo=UTC), calm())["season"] == "summer"


def test_moon_phases():
    new = datetime(2000, 1, 6, 18, 14, tzinfo=UTC)
    assert flags.compute(*BERLIN, new, calm())["moon"] == "new"
    assert flags.compute(*BERLIN, datetime(2000, 1, 21, 12, 0, tzinfo=UTC), calm())["moon"] == "full"


@pytest.mark.parametrize("w, level", [
    ({"weather_code": 0, "precipitation": 0, "wind_speed_10m": 2}, 0),
    ({"weather_code": 3, "precipitation": 0, "wind_speed_10m": 8}, 1),
    ({"weather_code": 61, "precipitation": 0.5, "wind_speed_10m": 2}, 2),
    ({"weather_code": 2, "precipitation": 0.3, "wind_speed_10m": 2}, 2),
    ({"weather_code": 63, "precipitation": 1.0, "wind_speed_10m": 9}, 3),
    ({"weather_code": 65, "precipitation": 5.0, "wind_speed_10m": 2}, 4),
    ({"weather_code": 95, "precipitation": 2.0, "wind_speed_10m": 2}, 5),
])
def test_weather_levels(w, level):
    assert flags.weather_level(w) == level


def test_send_text_order():
    assert flags.as_set({"time": "day", "season": "winter", "moon": "full", "weather": 2}) == \
        "time=day,season=winter,moon=full,weather=2"


def test_fetch_failure_keeps_last_weather():
    sent = []
    st = flags.Loop(*BERLIN, fetch=lambda la, lo: {"weather_code": 61, "precipitation": 1, "wind_speed_10m": 1},
                    send=sent.append)
    st.step(datetime(2026, 6, 21, 9, 0, tzinfo=UTC))
    st.fetch = lambda la, lo: (_ for _ in ()).throw(OSError("offline"))
    st.step(datetime(2026, 6, 21, 9, 10, tzinfo=UTC))
    assert sent[-1].endswith("weather=2,thaw=false")


def test_send_failure_does_not_stop_the_loop():
    def boom(s):
        raise OSError("board offline")
    st = flags.Loop(*BERLIN, fetch=lambda la, lo: calm(), send=boom)
    st.step(datetime(2026, 6, 21, 9, 0, tzinfo=UTC))     # no exception out


def test_far_west_sunset_is_evening():
    # San Francisco, 2026-06-22 03:30 UTC: just after sunset
    assert flags.compute(37.77, -122.42, datetime(2026, 6, 22, 3, 30, tzinfo=UTC), calm())["time"] == "evening"


def test_far_east_sunrise_is_morning():
    # Tokyo, 2026-06-20 20:00 UTC = 05:00 local, just after sunrise
    assert flags.compute(35.68, 139.69, datetime(2026, 6, 20, 20, 0, tzinfo=UTC), calm())["time"] == "morning"


@pytest.mark.parametrize("month, code, deg, thaw", [
    (12, 61, 0.5, "true"),       # it rains: rain whatever the thermometer says
    (12, 73, 3, "false"),        # it snows
    (12, 3, 9, "true"),          # no word on what falls: by the temperature
    (12, 3, -4, "false"),
    (6, 61, 20, "false")])       # only a winter can thaw
def test_thaw_is_a_winter_day_with_rain(month, code, deg, thaw):
    w = {**calm(), "weather_code": code, "temperature_2m": deg}
    assert flags.compute(*BERLIN, datetime(2026, month, 21, 11, 0, tzinfo=UTC), w)["thaw"] == thaw
