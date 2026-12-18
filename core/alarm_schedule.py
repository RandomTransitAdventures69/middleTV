"""Clock-time and alarm-schedule helpers used by the Clock app.

The functions here are deliberately Qt-independent so schedules, DST
behaviour, missed events and configuration corruption can be tested without a
display. All wall-clock values come from the system clock; no independent
time source is invented.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Iterable

REPEAT_DAILY = "daily"
REPEAT_WEEKDAYS = "weekdays"
REPEAT_WEEKENDS = "weekends"
REPEAT_ONCE = "once"

REPEAT_CHOICES = (
    (REPEAT_DAILY, "Every day"),
    (REPEAT_WEEKDAYS, "Weekdays"),
    (REPEAT_WEEKENDS, "Weekends"),
    (REPEAT_ONCE, "Once"),
)
REPEAT_LABELS = dict(REPEAT_CHOICES)
VALID_REPEATS = tuple(key for key, _ in REPEAT_CHOICES)

TIME_FORMAT_24H = "24h"
TIME_FORMAT_12H = "12h"
VALID_TIME_FORMATS = (TIME_FORMAT_24H, TIME_FORMAT_12H)

DEFAULT_LOOKBACK_HOURS = 12


def normalize_repeat(value: Any) -> str:
    """Return a supported repeat mode, falling back to daily."""
    text = str(value or "").strip().lower()
    return text if text in VALID_REPEATS else REPEAT_DAILY


def normalize_time_format(value: Any) -> str:
    """Return a supported clock display format, falling back to 24-hour."""
    text = str(value or "").strip().lower()
    if text in ("12", "12h", "12-hour", "ampm"):
        return TIME_FORMAT_12H
    return TIME_FORMAT_24H


def normalize_alarm(
    raw: Any,
    *,
    tone_ids: Iterable[str],
    default_tone: str,
) -> dict[str, Any] | None:
    """Validate one persisted alarm document.

    Invalid records are rejected rather than partially trusted. Missing
    optional fields get safe defaults; unknown tone/repeat values fall back to
    the default instead of causing a crash at ring time.
    """
    if not isinstance(raw, dict):
        return None
    try:
        hour = int(raw.get("hour", -1))
        minute = int(raw.get("minute", -1))
    except (TypeError, ValueError):
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None

    tone = raw.get("tone")
    valid_tones = set(tone_ids)
    if tone not in valid_tones:
        tone = default_tone

    alarm: dict[str, Any] = {
        "id": str(raw.get("id") or uuid.uuid4().hex),
        "hour": hour,
        "minute": minute,
        "tone": tone,
        "repeat": normalize_repeat(raw.get("repeat")),
        "enabled": bool(raw.get("enabled", True)),
    }
    if alarm["repeat"] == REPEAT_ONCE:
        alarm["date"] = normalize_iso_date(raw.get("date"))
    elif raw.get("date"):
        # Keep a valid date if present, but recurring alarms do not rely on it.
        normalized_date = normalize_iso_date(raw.get("date"))
        if normalized_date is not None:
            alarm["date"] = normalized_date
    return alarm


def normalize_iso_date(value: Any) -> str | None:
    """Return an ISO date string when the value is a real date, else None."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(str(value)).isoformat()
    except (TypeError, ValueError):
        return None


def local_now() -> datetime:
    """Authoritative local time, timezone-aware."""
    return datetime.now().astimezone()


def aware(value: datetime) -> datetime:
    """Attach the local timezone to a naive datetime without changing it."""
    return value if value.tzinfo is not None else value.astimezone()


def occurrences_for_day(
    alarm: dict[str, Any],
    day: date,
    *,
    tzinfo: Any = None,
) -> list[datetime]:
    """Return real instants for an alarm's wall-clock time on ``day``.

    A fall-back DST hour happens twice and yields two distinct instants. A
    spring-forward gap is normalised onto the first real instant so an alarm
    is never scheduled into a nonexistent minute.
    """
    zone = tzinfo or datetime.now().astimezone().tzinfo
    naive = datetime.combine(day, time(int(alarm["hour"]), int(alarm["minute"])))
    candidates = [naive.replace(tzinfo=zone, fold=fold) for fold in (0, 1)]
    if zone is None:
        return [naive]

    normalized = []
    for candidate in candidates:
        # Round-trip through UTC: astimezone(same_zone) leaves nonexistent
        # spring-forward wall times unchanged instead of normalising them.
        back = candidate.astimezone(timezone.utc).astimezone(zone)
        normalized.append((candidate, back))

    real = [back for _, back in normalized if back.replace(tzinfo=None) == naive]
    if not real:
        # Spring-forward gap: no wall-clock instant exists on this day. Use
        # the first real instant after the transition.
        real = [
            max(candidate.astimezone(timezone.utc) for candidate, _ in normalized)
            .astimezone(zone)
        ]
    unique = []
    seen_instants = set()
    for instant in sorted(real):
        identity = (instant.replace(tzinfo=None), instant.utcoffset())
        if identity not in seen_instants:
            seen_instants.add(identity)
            unique.append(instant)
    return unique


def make_occurrence(
    alarm: dict[str, Any],
    day: date,
    *,
    tzinfo: Any = None,
) -> datetime:
    """Build the first timezone-aware alarm instant for ``day``."""
    return occurrences_for_day(alarm, day, tzinfo=tzinfo)[0]


def occurrence_key(alarm_id: str, when: datetime) -> str:
    """Stable key for one alarm occurrence, including timezone offset."""
    return f"{alarm_id}|{aware(when).isoformat()}"


def _candidate_days(
    alarm: dict[str, Any],
    start: datetime,
    end: datetime,
) -> Iterable[date]:
    repeat = normalize_repeat(alarm.get("repeat"))
    if repeat == REPEAT_ONCE:
        value = normalize_iso_date(alarm.get("date"))
        if value is None:
            return
        yield date.fromisoformat(value)
        return

    current = start.date()
    while current <= end.date():
        if repeat == REPEAT_DAILY:
            yield current
        elif repeat == REPEAT_WEEKDAYS and current.weekday() < 5:
            yield current
        elif repeat == REPEAT_WEEKENDS and current.weekday() >= 5:
            yield current
        current += timedelta(days=1)


def due_alarms(
    alarms: Iterable[dict[str, Any]],
    fired: dict[str, Any],
    now: datetime,
    *,
    fired_keys: Iterable[str] = (),
    lookback_hours: int = DEFAULT_LOOKBACK_HOURS,
    tzinfo: Any = None,
) -> list[tuple[dict[str, Any], datetime]]:
    """Return enabled alarms whose scheduled time was missed or is due now.

    The scan covers a bounded lookback window so alarms missed during sleep,
    a restart or a temporary suspend still ring once. ``fired`` keeps the
    legacy date-per-alarm values; ``fired_keys`` disambiguates repeated DST
    hours and one-off schedules.
    """
    end = aware(now)
    start = end - timedelta(hours=max(0, lookback_hours))
    seen = set(fired_keys or ())
    legacy = {str(key): str(value) for key, value in (fired or {}).items()}
    due: list[tuple[dict[str, Any], datetime]] = []

    for alarm in alarms:
        if not isinstance(alarm, dict) or not alarm.get("enabled"):
            continue
        identifier = str(alarm.get("id") or "")
        if not identifier:
            continue
        key_prefix = f"{identifier}|"
        has_occurrence_keys = any(key.startswith(key_prefix) for key in seen)
        for day in _candidate_days(alarm, start, end):
            for when in occurrences_for_day(alarm, day, tzinfo=tzinfo):
                if when < start or when > end:
                    continue
                key = occurrence_key(identifier, when)
                legacy_match = (
                    not has_occurrence_keys
                    and legacy.get(identifier) == when.strftime("%Y-%m-%d")
                )
                if key in seen or legacy_match:
                    continue
                due.append((alarm, when))
    due.sort(key=lambda item: item[1])
    return due


def next_occurrence(
    alarm: dict[str, Any],
    after: datetime | None = None,
    *,
    tzinfo: Any = None,
) -> datetime | None:
    """Return the next future occurrence of ``alarm``, if one exists."""
    reference = aware(after) if after is not None else local_now()
    repeat = normalize_repeat(alarm.get("repeat"))
    if repeat == REPEAT_ONCE:
        value = normalize_iso_date(alarm.get("date"))
        if value is None:
            return None
        when = make_occurrence(alarm, date.fromisoformat(value), tzinfo=tzinfo)
        return when if when > reference else None

    day = reference.date()
    for _ in range(8):
        for candidate_day in _candidate_days(
            {**alarm, "repeat": repeat}, reference, datetime.combine(day, time(23, 59))
        ):
            when = make_occurrence(alarm, candidate_day, tzinfo=tzinfo)
            if when > reference:
                return when
        day += timedelta(days=1)
    return None


def format_clock_time(value: datetime, time_format: str) -> str:
    """Format the system time using the selected 12/24-hour mode."""
    value = aware(value)
    if normalize_time_format(time_format) == TIME_FORMAT_12H:
        return value.strftime("%I:%M:%S %p")
    return value.strftime("%H:%M:%S")


def format_clock_date(value: datetime) -> str:
    """Formatted local date with timezone abbreviation when available."""
    value = aware(value)
    label = value.strftime("%A, %B %d, %Y")
    zone = value.strftime("%Z")
    return f"{label} · {zone}" if zone else label
