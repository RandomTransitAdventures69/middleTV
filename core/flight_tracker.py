"""Validation and display normalization for live ADS-B aircraft reports."""

import json
import math
from pathlib import Path

from core.config import CONFIG_DIR


class FlightTrackerError(ValueError):
    pass


def load_location(path=None):
    location_path = Path(path or CONFIG_DIR / "location.json")
    try:
        location = json.loads(location_path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise FlightTrackerError("Set a location before searching for nearby aircraft.") from error
    except (OSError, json.JSONDecodeError) as error:
        raise FlightTrackerError(f"Could not read the saved location: {error}") from error
    if not isinstance(location, dict):
        raise FlightTrackerError("The saved location must be a JSON object.")
    try:
        latitude = float(location["latitude"])
        longitude = float(location["longitude"])
    except (KeyError, TypeError, ValueError) as error:
        raise FlightTrackerError("The saved location needs numeric latitude and longitude.") from error
    if (
        not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        raise FlightTrackerError("The saved latitude or longitude is outside the valid range.")
    return {
        "latitude": latitude,
        "longitude": longitude,
        "city": str(location.get("city") or "").strip(),
        "state": str(location.get("state") or "").strip(),
    }


def normalize_aircraft(payload):
    if not isinstance(payload, dict):
        raise FlightTrackerError("The flight service returned an unexpected response.")
    records = payload.get("aircraft") if "aircraft" in payload else payload.get("ac")
    if not isinstance(records, list):
        raise FlightTrackerError("The flight service returned an unexpected response.")
    by_icao = {}
    provider_now = payload.get("now")
    provider_now = (
        provider_now
        if isinstance(provider_now, (int, float))
        and not isinstance(provider_now, bool)
        and math.isfinite(provider_now)
        else None
    )
    if provider_now is not None and provider_now > 100_000_000_000:
        provider_now /= 1000
    for item in records:
        if not isinstance(item, dict):
            continue
        try:
            if isinstance(item.get("lat"), bool) or isinstance(item.get("lon"), bool):
                continue
            latitude = float(item["lat"])
            longitude = float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if (
            not math.isfinite(latitude)
            or not math.isfinite(longitude)
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            continue
        icao = str(item.get("hex") or "").strip().upper()
        if not icao:
            continue
        altitude = item.get("alt_baro")
        if altitude is None:
            altitude = item.get("alt_geom")
        if isinstance(altitude, bool):
            altitude = None
        elif isinstance(altitude, (int, float)) and math.isfinite(altitude):
            altitude = round(altitude)
        else:
            altitude = str(altitude or "").strip()
        speed = item.get("gs")
        speed = (
            round(speed)
            if isinstance(speed, (int, float))
            and not isinstance(speed, bool)
            and math.isfinite(speed)
            else None
        )
        track = item.get("track")
        track = (
            round(track) % 360
            if isinstance(track, (int, float))
            and not isinstance(track, bool)
            and math.isfinite(track)
            else None
        )
        seen = item.get("seen")
        seen = (
            round(seen)
            if isinstance(seen, (int, float))
            and not isinstance(seen, bool)
            and math.isfinite(seen)
            and seen >= 0
            else None
        )
        seen_pos = item.get("seen_pos")
        seen_pos = (
            round(seen_pos)
            if isinstance(seen_pos, (int, float))
            and not isinstance(seen_pos, bool)
            and math.isfinite(seen_pos)
            and seen_pos >= 0
            else None
        )
        observed_at = (
            round(provider_now - seen)
            if provider_now is not None and seen is not None
            else None
        )
        normalized = {
            "icao": icao,
            "callsign": str(item.get("flight") or "").strip() or "Callsign unavailable",
            "latitude": latitude,
            "longitude": longitude,
            "altitude": altitude,
            "speed": speed,
            "track": track,
            "aircraft_type": str(item.get("t") or "").strip(),
            "registration": str(item.get("r") or "").strip(),
            "category": str(item.get("category") or "").strip(),
            "squawk": str(item.get("squawk") or "").strip(),
            "vertical_rate": (
                round(item["baro_rate"])
                if isinstance(item.get("baro_rate"), (int, float))
                and not isinstance(item.get("baro_rate"), bool)
                and math.isfinite(item["baro_rate"])
                else None
            ),
            "on_ground": altitude == "ground",
            "seen_age": seen,
            "seen_pos_age": seen_pos,
            "observed_at": observed_at,
        }
        previous = by_icao.get(icao)
        if previous is None or _freshness_key(normalized) < _freshness_key(previous):
            by_icao[icao] = normalized
    return list(by_icao.values())


def _freshness_key(aircraft):
    """Prefer the most recently seen record when a response repeats an ICAO."""
    return (
        aircraft["seen_age"] if aircraft["seen_age"] is not None else math.inf,
        aircraft["seen_pos_age"] if aircraft["seen_pos_age"] is not None else math.inf,
    )
