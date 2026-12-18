from datetime import datetime, timezone
import json
from pathlib import Path

import cv2
import numpy as np

from app.workers.run_demo import load_zones_from_file, main as run_demo_main
from app.workers.stream_worker import StreamWorker
from app.workers.tracker import TrackedPerson
from app.workers.zone_engine import (
    ZoneConfig,
    ZoneEngine,
    is_zone_active,
    normalize_to_pixel_polygon,
    point_in_polygon,
)


def _sample_zone(dwell_seconds: float = 2.0, is_enabled: bool = True, schedule=None) -> ZoneConfig:
    return ZoneConfig(
        id="zone-1",
        name="Vault",
        polygon=[[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]],
        severity="high",
        schedule=schedule,
        dwell_seconds=dwell_seconds,
        is_enabled=is_enabled,
    )


def test_zone_geometry_normalized_to_pixels_and_bottom_center() -> None:
    zone = _sample_zone()
    pixel_poly = normalize_to_pixel_polygon(zone.polygon, frame_width=1000, frame_height=800)
    assert pixel_poly == [(250, 200), (750, 200), (750, 600), (250, 600)]

    inside_person = TrackedPerson(track_id=1, bbox=(400.0, 200.0, 500.0, 450.0), confidence=0.9)
    # bottom_center = (450, 450) -> inside [250..750, 200..600]
    assert point_in_polygon(inside_person.bottom_center, pixel_poly) is True

    # Head inside, feet (bottom_center) below zone -> outside
    outside_person = TrackedPerson(track_id=2, bbox=(400.0, 300.0, 500.0, 650.0), confidence=0.9)
    assert point_in_polygon(outside_person.bottom_center, pixel_poly) is False

    # Boundary point counts as inside
    assert point_in_polygon((250.0, 200.0), pixel_poly) is True


def test_schedule_checking_daytime_overnight_and_weekdays() -> None:
    assert is_zone_active(None) is True
    assert is_zone_active("24/7") is True
    assert is_zone_active({"mode": "24/7"}) is True

    daytime = {"start": "09:00", "end": "17:00"}
    assert is_zone_active(daytime, now=datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)) is True
    assert is_zone_active(daytime, now=datetime(2026, 12, 18, 18, 0, tzinfo=timezone.utc)) is False

    overnight = {"start": "22:00", "end": "06:00"}
    assert is_zone_active(overnight, now=datetime(2026, 12, 18, 23, 30, tzinfo=timezone.utc)) is True
    assert is_zone_active(overnight, now=datetime(2026, 12, 19, 3, 0, tzinfo=timezone.utc)) is True
    assert is_zone_active(overnight, now=datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)) is False

    friday_night = {"start": "22:00", "end": "06:00", "days": ["fri"]}
    # 2026-12-18 is Friday
    assert is_zone_active(friday_night, now=datetime(2026, 12, 18, 23, 0, tzinfo=timezone.utc)) is True
    # Saturday 02:00 is still Friday's overnight window
    assert is_zone_active(friday_night, now=datetime(2026, 12, 19, 2, 0, tzinfo=timezone.utc)) is True
    # Sunday 02:00 is outside Friday's window
    assert is_zone_active(friday_night, now=datetime(2026, 12, 20, 2, 0, tzinfo=timezone.utc)) is False


def test_dwell_threshold_and_exit_reset() -> None:
    engine = ZoneEngine([_sample_zone(dwell_seconds=2.0)], cooldown_seconds=60.0)
    person_in = [TrackedPerson(track_id=7, bbox=(450.0, 300.0, 550.0, 500.0), confidence=0.88)]

    assert engine.evaluate(person_in, 1000, 800, timestamp=0.0) == []
    assert engine.evaluate(person_in, 1000, 800, timestamp=1.5) == []

    # Leaves before threshold -> dwell timer resets
    assert engine.evaluate([], 1000, 800, timestamp=1.8) == []

    # Re-enters at t=3.0; at t=4.5 dwell is only 1.5s -> no event yet
    assert engine.evaluate(person_in, 1000, 800, timestamp=3.0) == []
    assert engine.evaluate(person_in, 1000, 800, timestamp=4.5) == []

    # At t=5.1 dwell is 2.1s > 2.0s -> fires exactly once
    events = engine.evaluate(person_in, 1000, 800, timestamp=5.1)
    assert len(events) == 1
    assert events[0].track_id == 7
    assert events[0].zone_id == "zone-1"

    # Staying inside produces no duplicate events
    assert engine.evaluate(person_in, 1000, 800, timestamp=8.0) == []


def test_cooldown_and_disabled_zone_behavior() -> None:
    engine = ZoneEngine([_sample_zone(dwell_seconds=1.0)], cooldown_seconds=30.0)
    person_in = [TrackedPerson(track_id=3, bbox=(450.0, 300.0, 550.0, 500.0), confidence=0.92)]

    assert engine.evaluate(person_in, 1000, 800, timestamp=0.0) == []
    first = engine.evaluate(person_in, 1000, 800, timestamp=1.2)
    assert len(first) == 1

    # Exits and quickly re-enters within 30s cooldown -> suppressed
    assert engine.evaluate([], 1000, 800, timestamp=5.0) == []
    assert engine.evaluate(person_in, 1000, 800, timestamp=10.0) == []
    assert engine.evaluate(person_in, 1000, 800, timestamp=12.0) == []

    # Exits and re-enters after cooldown passes -> emits second alert
    assert engine.evaluate([], 1000, 800, timestamp=31.0) == []
    assert engine.evaluate(person_in, 1000, 800, timestamp=32.0) == []
    second = engine.evaluate(person_in, 1000, 800, timestamp=33.5)
    assert len(second) == 1

    # Disabled zone never emits events
    disabled_engine = ZoneEngine([_sample_zone(dwell_seconds=0.0, is_enabled=False)], cooldown_seconds=0.0)
    assert disabled_engine.evaluate(person_in, 1000, 800, timestamp=0.0) == []
    assert disabled_engine.evaluate(person_in, 1000, 800, timestamp=5.0) == []


def test_stream_worker_and_run_demo_cli_on_sample_video(tmp_path: Path, monkeypatch, capsys) -> None:
    video_path = tmp_path / "demo.avi"
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(str(video_path), fourcc, 2.0, (320, 240))
    assert writer.isOpened()
    for _ in range(8):
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        writer.write(frame)
    writer.release()

    zones_path = tmp_path / "zones.json"
    zones_path.write_text(
        json.dumps(
            [
                {
                    "id": "z-entry",
                    "name": "Restricted Entry",
                    "polygon": [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]],
                    "severity": "high",
                    "dwell_seconds": 1.0,
                    "is_enabled": True,
                }
            ]
        ),
        encoding="utf-8",
    )

    loaded_zones = load_zones_from_file(zones_path)
    assert len(loaded_zones) == 1

    class StubTracker:
        def __init__(self, **_kwargs) -> None:
            self.calls = 0

        def track(self, _frame):
            self.calls += 1
            return [TrackedPerson(track_id=11, bbox=(120.0, 60.0, 180.0, 160.0), confidence=0.95)]

    monkeypatch.setattr("app.workers.run_demo.PersonTracker", StubTracker)

    exit_code = run_demo_main(
        [
            "--source",
            str(video_path),
            "--zones",
            str(zones_path),
            "--fps",
            "2",
            "--cooldown",
            "60",
            "--no-display",
        ]
    )
    assert exit_code == 0
    captured = capsys.readouterr()
    assert captured.out.count("[INTRUSION]") == 1
    assert "track_id=11" in captured.out
    assert "Restricted Entry" in captured.out

    # Direct StreamWorker check produces annotated frames with zone/box drawings
    worker = StreamWorker(
        source=str(video_path),
        tracker=StubTracker(),
        zone_engine=ZoneEngine(loaded_zones, cooldown_seconds=60.0),
        inference_fps=2.0,
    )
    annotated_frames: list[np.ndarray] = []
    worker.run(on_frame=lambda img, _t, _e: annotated_frames.append(img) or True)
    assert len(annotated_frames) == 8
    assert annotated_frames[0].shape == (240, 320, 3)
    assert np.any(annotated_frames[0] != 0)
