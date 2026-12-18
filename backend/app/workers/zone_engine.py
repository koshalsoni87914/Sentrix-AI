from dataclasses import dataclass, field
from datetime import datetime, time as dt_time, timezone
import time
from typing import Any

from shapely.geometry import Point, Polygon

from app.workers.tracker import TrackedPerson

_DAY_MAP = {
    "mon": 0,
    "monday": 0,
    "tue": 1,
    "tuesday": 1,
    "wed": 2,
    "wednesday": 2,
    "thu": 3,
    "thursday": 3,
    "fri": 4,
    "friday": 4,
    "sat": 5,
    "saturday": 5,
    "sun": 6,
    "sunday": 6,
}


@dataclass(frozen=True)
class ZoneConfig:
    """Normalized restricted zone definition consumed by ZoneEngine."""

    id: str
    name: str
    polygon: list[list[float]]
    severity: str = "medium"
    schedule: dict[str, Any] | str | None = None
    dwell_seconds: float = 2.0
    is_enabled: bool = True


@dataclass(frozen=True)
class IntrusionEvent:
    """Intrusion event emitted when a tracked person exceeds zone dwell threshold."""

    zone_id: str
    zone_name: str
    track_id: int
    confidence: float
    severity: str
    detected_at: datetime
    bbox: tuple[float, float, float, float]
    dwell_seconds: float


@dataclass
class _TrackZoneState:
    entered_at: float | None = None
    alerted_this_entry: bool = False
    last_alert_at: float | None = None


def normalize_to_pixel_polygon(
    polygon: list[list[float]],
    frame_width: int,
    frame_height: int,
) -> list[tuple[int, int]]:
    """Convert normalized [x, y] points (0.0-1.0) to pixel coordinates."""
    if frame_width <= 0 or frame_height <= 0:
        raise ValueError("Frame dimensions must be positive")
    return [
        (int(round(pt[0] * frame_width)), int(round(pt[1] * frame_height)))
        for pt in polygon
    ]


def point_in_polygon(
    point: tuple[float, float],
    pixel_polygon: list[tuple[int, int]],
) -> bool:
    """Return True if point (x, y) lies inside or on the boundary of pixel_polygon."""
    if len(pixel_polygon) < 3:
        return False
    poly = Polygon(pixel_polygon)
    if not poly.is_valid:
        poly = poly.buffer(0)
    if poly.is_empty:
        return False
    return bool(poly.covers(Point(point[0], point[1])))


def _parse_hhmm(value: str) -> dt_time:
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid HH:MM time string: {value!r}")
    return dt_time(hour=int(parts[0]), minute=int(parts[1]))


def _parse_days(raw_days: list[Any]) -> set[int]:
    days: set[int] = set()
    for item in raw_days:
        if isinstance(item, int):
            if 0 <= item <= 6:
                days.add(item)
        elif isinstance(item, str):
            mapped = _DAY_MAP.get(item.strip().lower())
            if mapped is not None:
                days.add(mapped)
    return days


def is_zone_active(
    schedule: dict[str, Any] | str | None,
    now: datetime | None = None,
) -> bool:
    """Evaluate whether a zone schedule is active at the given datetime."""
    if schedule is None:
        return True
    if isinstance(schedule, str):
        return schedule.strip().lower() in ("", "24/7", "always")
    if not schedule or schedule.get("always") is True:
        return True
    mode = str(schedule.get("mode", "")).strip().lower()
    if mode in ("24/7", "always"):
        return True

    current = now or datetime.now(timezone.utc)
    current_time = current.time()

    start_raw = schedule.get("start")
    end_raw = schedule.get("end")
    days_raw = schedule.get("days")
    allowed_days = _parse_days(days_raw) if isinstance(days_raw, list) and days_raw else None

    if start_raw and end_raw:
        start_t = _parse_hhmm(str(start_raw))
        end_t = _parse_hhmm(str(end_raw))

        if start_t <= end_t:
            in_window = start_t <= current_time <= end_t
            day_ok = True if allowed_days is None else current.weekday() in allowed_days
            return in_window and day_ok

        # Overnight window (e.g., 22:00 - 06:00)
        if current_time >= start_t:
            return True if allowed_days is None else current.weekday() in allowed_days
        if current_time <= end_t:
            prev_day = (current.weekday() - 1) % 7
            return True if allowed_days is None else prev_day in allowed_days
        return False

    if allowed_days is not None:
        return current.weekday() in allowed_days

    return True


class ZoneEngine:
    """Evaluates tracked person positions against restricted zones with dwell & cooldown."""

    def __init__(self, zones: list[ZoneConfig], cooldown_seconds: float = 60.0) -> None:
        self.zones = zones
        self.cooldown_seconds = cooldown_seconds
        self._states: dict[tuple[int, str], _TrackZoneState] = {}

    def _reset_zone_entries(self, zone_id: str, keep_track_ids: set[int] | None = None) -> None:
        for (tid, zid), state in self._states.items():
            if zid != zone_id:
                continue
            if keep_track_ids is not None and tid in keep_track_ids:
                continue
            state.entered_at = None
            state.alerted_this_entry = False

    def evaluate(
        self,
        tracks: list[TrackedPerson],
        frame_width: int,
        frame_height: int,
        timestamp: float | None = None,
        now: datetime | None = None,
    ) -> list[IntrusionEvent]:
        """Evaluate all tracks against active zones and return newly triggered events."""
        ts = time.monotonic() if timestamp is None else timestamp
        dt = datetime.now(timezone.utc) if now is None else now
        events: list[IntrusionEvent] = []

        for zone in self.zones:
            if not zone.is_enabled or not is_zone_active(zone.schedule, now=dt):
                self._reset_zone_entries(zone.id)
                continue

            pixel_poly = normalize_to_pixel_polygon(zone.polygon, frame_width, frame_height)
            inside_track_ids: set[int] = set()

            for track in tracks:
                if not point_in_polygon(track.bottom_center, pixel_poly):
                    continue

                inside_track_ids.add(track.track_id)
                key = (track.track_id, zone.id)
                state = self._states.setdefault(key, _TrackZoneState())

                if state.entered_at is None:
                    state.entered_at = ts

                dwell = ts - state.entered_at
                cooldown_ok = (
                    state.last_alert_at is None
                    or (ts - state.last_alert_at) >= self.cooldown_seconds
                )

                if dwell > zone.dwell_seconds and not state.alerted_this_entry and cooldown_ok:
                    state.alerted_this_entry = True
                    state.last_alert_at = ts
                    events.append(
                        IntrusionEvent(
                            zone_id=zone.id,
                            zone_name=zone.name,
                            track_id=track.track_id,
                            confidence=track.confidence,
                            severity=zone.severity,
                            detected_at=dt,
                            bbox=track.bbox,
                            dwell_seconds=dwell,
                        )
                    )

            self._reset_zone_entries(zone.id, keep_track_ids=inside_track_ids)

        return events
