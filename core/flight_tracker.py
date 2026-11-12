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
    if not isinstance(payload, dict) or not isinstance(payload.get("aircraft"), list):
        raise FlightTrackerError("The flight service returned an unexpected response.")
    aircraft = []
    for item in payload["aircraft"]:
        if not isinstance(item, dict):
            continue
        try:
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
        altitude = item.get("alt_baro", item.get("alt_geom"))
        if isinstance(altitude, bool):
            altitude = None
        elif isinstance(altitude, (int, float)) and math.isfinite(altitude):
            altitude = round(altitude)
        else:
            altitude = str(altitude or "").strip()
        speed = item.get("gs")
        speed = round(speed) if isinstance(speed, (int, float)) and math.isfinite(speed) else None
        track = item.get("track")
        track = round(track) % 360 if isinstance(track, (int, float)) and math.isfinite(track) else None
        aircraft.append({
            "icao": icao,
            "callsign": str(item.get("flight") or "").strip() or icao,
            "latitude": latitude,
            "longitude": longitude,
            "altitude": altitude,
            "speed": speed,
            "track": track,
            "aircraft_type": str(item.get("t") or "").strip(),
            "registration": str(item.get("r") or "").strip(),
            "category": str(item.get("category") or "").strip(),
            "on_ground": altitude == "ground",
        })
    return aircraft
