#!/usr/bin/env python3
"""Sets the animations' values on a picture without Home Assistant: time of day (by the sun),
season, moon phase and the weather level, from the coordinates and the free Open-Meteo
forecast (no key). The same keys as ha/blueprints/led_picture_flags.yaml:

  time    = morning | day | evening | night   (sun above 10 deg = day, below -6 deg = night)
  season  = spring | summer | autumn | winter (by month, flipped south of the equator)
  moon    = new | first | full | last
  weather = 0 calm, 1 windy (> 6 m/s), 2 rain or snow (>= 0.3 mm/h), 3 rain with wind,
            4 pouring / hail (>= 4 mm/h), 5 thunderstorm
  thaw    = true | false (winter, but what falls is rain: above zero)

  tools/flags.py --profile P.json --lat 52.52 --lon 13.40           # once
  tools/flags.py --host 192.168.1.50 --lat .. --lon .. --every 600  # every 10 minutes

Run it from cron / a systemd timer, or with --every as a service. Board or network down: it
says so and keeps going (the last known weather is kept)."""
import argparse
import json
import math
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

KEYS = ("time", "season", "moon", "weather", "thaw")
SNOW_CODES = (71, 73, 75, 77, 85, 86)        # WMO: snow fall, snow grains, snow showers
NEW_MOON = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
SYNODIC = 29.530588853


def sun(lat, lon, now):
    """(elevation in degrees, rising: before the solar noon) - NOAA's approximation"""
    d = now.astimezone(timezone.utc)
    doy = d.timetuple().tm_yday
    hour = d.hour + d.minute / 60 + d.second / 3600
    g = 2 * math.pi / 365 * (doy - 1 + (hour - 12) / 24)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    tst = hour * 60 + eqt + 4 * lon                  # true solar time, minutes
    ha = math.radians((tst / 4) % 360 - 180)        # hour angle, -180..180 (0 = solar noon)
    la = math.radians(lat)
    cos_z = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    elev = 90 - math.degrees(math.acos(max(-1.0, min(1.0, cos_z))))
    return elev, ha < 0


def weather_level(w):
    """Open-Meteo current weather (weather_code WMO, precipitation mm, wind_speed_10m m/s) -> 0..5"""
    code, mm, wind = int(w.get("weather_code", 0)), float(w.get("precipitation", 0)), float(w.get("wind_speed_10m", 0))
    if code >= 95:
        return 5
    if mm >= 4 or code in (65, 67, 82, 86):
        return 4
    rain = mm >= 0.3 or 51 <= code <= 67 or 71 <= code <= 77 or 80 <= code <= 86
    windy = wind > 6
    if rain:
        return 3 if windy else 2
    return 1 if windy else 0


def thaw(season, w):
    """Winter, but what falls is rain: the code says rain, or says nothing of the kind and it is 2 C or more"""
    if season != "winter" or not w:
        return False
    code = int(w.get("weather_code", 0))
    return code not in SNOW_CODES and (51 <= code <= 67 or 80 <= code <= 82 or float(w.get("temperature_2m", 0)) >= 2)


def compute(lat, lon, now, weather):
    elev, rising = sun(lat, lon, now)
    t = "night" if elev < -6 else "day" if elev >= 10 else "morning" if rising else "evening"
    m = now.month if lat >= 0 else (now.month + 5) % 12 + 1
    season = "winter" if m in (12, 1, 2) else "spring" if m in (3, 4, 5) else "summer" if m in (6, 7, 8) else "autumn"
    ph = ((now - NEW_MOON).total_seconds() / 86400 / SYNODIC) % 1
    moon = "new" if ph < .125 or ph >= .875 else "first" if ph < .375 else "full" if ph < .625 else "last"
    return {"time": t, "season": season, "moon": moon, "weather": weather_level(weather) if weather else 0,
            "thaw": str(thaw(season, weather)).lower()}


def as_set(f):
    return ",".join(f"{k}={f[k]}" for k in KEYS if k in f)


def fetch_weather(lat, lon):
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
           "&current=weather_code,precipitation,wind_speed_10m,temperature_2m&wind_speed_unit=ms")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "led-picture-flags"}),
                                timeout=15) as r:
        return json.loads(r.read())["current"]


class Loop:
    """one step = fetch the weather (keep the last one on failure), compute, send"""
    def __init__(self, lat, lon, fetch=fetch_weather, send=print):
        self.lat, self.lon, self.fetch, self.send, self.weather = lat, lon, fetch, send, None

    def step(self, now=None):
        now = now or datetime.now(timezone.utc)
        try:
            self.weather = self.fetch(self.lat, self.lon)
        except Exception as e:
            print(f"weather: {e} (keeping the last one)", file=sys.stderr)
        text = as_set(compute(self.lat, self.lon, now, self.weather))
        try:
            self.send(text)
        except Exception as e:
            print(f"picture: {e}", file=sys.stderr)
        return text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--host")
    g.add_argument("--profile")
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--every", type=int, help="seconds between runs (default: run once)")
    ap.add_argument("-n", "--dry-run", action="store_true", help="print, do not send")
    a = ap.parse_args()
    from led import board_from
    bd = None if a.dry_run else board_from(a)
    loop = Loop(a.lat, a.lon, send=(lambda s: None) if a.dry_run else (lambda s: bd.flags(set=s)))
    while True:
        print(loop.step())
        if not a.every:
            return
        time.sleep(a.every)


if __name__ == "__main__":
    main()
