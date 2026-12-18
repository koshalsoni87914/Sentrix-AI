from collections.abc import Callable
from pathlib import Path
import time
from typing import Any

import cv2
import numpy as np

from app.workers.tracker import PersonTracker, TrackedPerson
from app.workers.zone_engine import (
    IntrusionEvent,
    ZoneEngine,
    is_zone_active,
    normalize_to_pixel_polygon,
)

_SEVERITY_COLORS: dict[str, tuple[int, int, int]] = {
    "low": (0, 200, 255),
    "medium": (0, 165, 255),
    "high": (0, 0, 255),
}


def annotate_frame(
    frame: np.ndarray,
    tracks: list[TrackedPerson],
    zone_engine: ZoneEngine,
    events: list[IntrusionEvent] | None = None,
) -> np.ndarray:
    """Draw zone polygons, tracked person bounding boxes, IDs, and alert banners on a frame."""
    annotated = frame.copy()
    height, width = annotated.shape[:2]

    for zone in zone_engine.zones:
        if not zone.is_enabled:
            continue
        active = is_zone_active(zone.schedule)
        color = _SEVERITY_COLORS.get(zone.severity.lower(), (0, 165, 255)) if active else (128, 128, 128)
        pts = np.array(normalize_to_pixel_polygon(zone.polygon, width, height), dtype=np.int32)
        if len(pts) >= 3:
            cv2.polylines(annotated, [pts], isClosed=True, color=color, thickness=2)
            label_pos = (int(pts[0][0]), max(20, int(pts[0][1]) - 8))
            cv2.putText(
                annotated,
                f"{zone.name} ({zone.severity})",
                label_pos,
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                2,
                cv2.LINE_AA,
            )

    alert_track_ids = {ev.track_id for ev in (events or [])}
    for track in tracks:
        x1, y1, x2, y2 = [int(round(v)) for v in track.bbox]
        box_color = (0, 0, 255) if track.track_id in alert_track_ids else (0, 255, 0)
        cv2.rectangle(annotated, (x1, y1), (x2, y2), box_color, 2)
        bc_x, bc_y = [int(round(v)) for v in track.bottom_center]
        cv2.circle(annotated, (bc_x, bc_y), 4, (255, 255, 0), -1)
        cv2.putText(
            annotated,
            f"ID {track.track_id} ({track.confidence:.2f})",
            (x1, max(18, y1 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            box_color,
            2,
            cv2.LINE_AA,
        )

    if events:
        banner = f"INTRUSION: {', '.join(f'{e.zone_name} [ID {e.track_id}]' for e in events)}"
        cv2.putText(
            annotated,
            banner,
            (12, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 0, 255),
            2,
            cv2.LINE_AA,
        )

    return annotated


class StreamWorker:
    """Reads video/RTSP frames, runs detection/tracking/zone evaluation, and auto-reconnects."""

    def __init__(
        self,
        source: str,
        tracker: PersonTracker,
        zone_engine: ZoneEngine,
        inference_fps: float = 5.0,
        initial_backoff: float = 1.0,
        max_backoff: float = 30.0,
        max_reconnects: int | None = None,
        loop: bool = False,
    ) -> None:
        self.source = source
        self.tracker = tracker
        self.zone_engine = zone_engine
        self.inference_fps = max(0.5, inference_fps)
        self.initial_backoff = initial_backoff
        self.max_backoff = max_backoff
        self.max_reconnects = max_reconnects
        self.loop = loop
        self.is_file_source = not source.lower().startswith(("rtsp://", "rtsps://", "http://", "https://"))
        self._stop_requested = False

    def stop(self) -> None:
        """Signal the worker loop to exit cleanly."""
        self._stop_requested = True

    def _is_valid_file_source(self) -> bool:
        return self.is_file_source and Path(self.source).exists()

    def process_frame(
        self,
        frame: np.ndarray,
        timestamp: float | None = None,
    ) -> tuple[list[TrackedPerson], list[IntrusionEvent], np.ndarray]:
        """Run tracking, zone evaluation, and annotation on a single frame."""
        height, width = frame.shape[:2]
        tracks = self.tracker.track(frame)
        events = self.zone_engine.evaluate(
            tracks=tracks,
            frame_width=width,
            frame_height=height,
            timestamp=timestamp,
        )
        annotated = annotate_frame(frame, tracks, self.zone_engine, events)
        return tracks, events, annotated

    def run(
        self,
        on_event: Callable[[IntrusionEvent, np.ndarray, np.ndarray], None] | None = None,
        on_frame: Callable[[np.ndarray, list[TrackedPerson], list[IntrusionEvent]], bool | None] | None = None,
        max_frames: int | None = None,
        use_video_timestamps: bool | None = None,
    ) -> int:
        """Run the capture -> detect -> track -> zone loop with exponential backoff reconnect."""
        backoff = self.initial_backoff
        reconnects = 0
        processed_frames = 0
        use_pos_ts = (self.is_file_source and not self.loop) if use_video_timestamps is None else use_video_timestamps
        min_interval = 1.0 / self.inference_fps

        while not self._stop_requested:
            cap = cv2.VideoCapture(self.source)
            if not cap.isOpened():
                cap.release()
                if self.max_reconnects is not None and reconnects >= self.max_reconnects:
                    break
                time.sleep(backoff)
                backoff = min(backoff * 2.0, self.max_backoff)
                reconnects += 1
                continue

            backoff = self.initial_backoff
            source_fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
            frame_step = max(1, int(round(source_fps / self.inference_fps))) if (self.is_file_source and source_fps > self.inference_fps) else 1
            frame_idx = 0
            last_infer_at = 0.0
            stream_ended = False

            try:
                while not self._stop_requested:
                    if not self.is_file_source:
                        # Drain stale buffered frame on live RTSP/HTTP streams to minimize latency
                        cap.grab()
                        ok, frame = cap.retrieve()
                    else:
                        ok, frame = cap.read()

                    if not ok or frame is None:
                        stream_ended = True
                        break

                    if self.is_file_source and frame_step > 1 and (frame_idx % frame_step != 0):
                        frame_idx += 1
                        continue
                    frame_idx += 1

                    now_mono = time.monotonic()
                    if not self.is_file_source and (now_mono - last_infer_at) < min_interval:
                        continue
                    last_infer_at = now_mono

                    ts = (cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0) if use_pos_ts else now_mono
                    if use_pos_ts and ts <= 0.0 and source_fps > 0.0:
                        ts = frame_idx / source_fps

                    tracks, events, annotated = self.process_frame(frame, timestamp=ts)
                    processed_frames += 1

                    if on_event is not None:
                        for event in events:
                            on_event(event, frame, annotated)

                    if on_frame is not None:
                        should_continue = on_frame(annotated, tracks, events)
                        if should_continue is False:
                            self._stop_requested = True
                            break

                    if max_frames is not None and processed_frames >= max_frames:
                        self._stop_requested = True
                        break

                    if self.loop and self.is_file_source:
                        time.sleep(min_interval)
            finally:
                cap.release()

            if self._stop_requested:
                break
            if stream_ended and self._is_valid_file_source():
                if self.loop:
                    continue
                break

            if self.max_reconnects is not None and reconnects >= self.max_reconnects:
                break
            time.sleep(backoff)
            backoff = min(backoff * 2.0, self.max_backoff)
            reconnects += 1

        return processed_frames
