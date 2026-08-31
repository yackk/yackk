"""Static configuration for the POC 01 pipeline."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CityLocation:
    name: str
    lat: float
    lon: float
    timezone: str
    windy_label: str  # human-readable label used in generated prompts/scripts


# POC 01 only needs Tokyo, but keeping this as a small lookup table (rather than
# hardcoding coordinates inline) is what lets us add a second city later without
# touching pipeline logic.
CITY_COORDS: dict[str, CityLocation] = {
    "Tokyo": CityLocation(name="Tokyo", lat=35.6762, lon=139.6503, timezone="Asia/Tokyo", windy_label="도쿄"),
}

FORECAST_HOURS = 48

# Chromium shipped in this dev environment. Production deployments should just
# rely on `playwright install chromium` instead; this is only used as a
# fallback when that isn't found (see windy_capture.py).
LOCAL_CHROMIUM_PATH = "/opt/pw-browsers/chromium"
