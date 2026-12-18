import argparse
import json
from pathlib import Path
from typing import Any

import cv2

from app.workers.stream_worker import StreamWorker
from app.workers.tracker import PersonTracker
from app.workers.zone_engine import IntrusionEvent, ZoneConfig, ZoneEngine


def load_zones_from_file(zones_path: Path) -> list[ZoneConfig]:
    """Load restricted zone definitions from a JSON file."""
    raw: Any = json.loads(zones_path.read_text(encoding="utf-8"))
    items = raw["zones"] if isinstance(raw, dict) and "zones" in raw else raw
    zones: list[ZoneConfig] = []
    for idx, item in enumerate(items):
        zones.append(
            ZoneConfig(
                id=str(item.get("id", f"zone-{idx + 1}")),
                name=str(item.get("name", f"Zone {idx + 1}")),
                polygon=item["polygon"],
                severity=str(item.get("severity", "medium")),
                schedule=item.get("schedule"),
                dwell_seconds=float(item.get("dwell_seconds", 2.0)),
                is_enabled=bool(item.get("is_enabled", True)),
            )
        )
    return zones


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run standalone Sentrix AI detection, ByteTrack tracking, and zone intrusion demo."
    )
    parser.add_argument("--source", required=True, help="Path to sample video file or RTSP URL")
    parser.add_argument("--zones", required=True, help="Path to zones JSON file")
    parser.add_argument("--model", default="yolov8n.pt", help="Ultralytics YOLO model path (default: yolov8n.pt)")
    parser.add_argument("--conf", type=float, default=0.5, help="Detection confidence threshold (default: 0.5)")
    parser.add_argument("--fps", type=float, default=5.0, help="Target inference FPS (default: 5.0)")
    parser.add_argument("--cooldown", type=float, default=60.0, help="Alert cooldown in seconds (default: 60.0)")
    parser.add_argument("--output", default=None, help="Optional path to save annotated output video")
    parser.add_argument("--no-display", action="store_true", help="Run headless without opening a GUI window")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    zones = load_zones_from_file(Path(args.zones))
    tracker = PersonTracker(model_path=args.model, confidence_threshold=args.conf)
    engine = ZoneEngine(zones=zones, cooldown_seconds=args.cooldown)
    worker = StreamWorker(
        source=args.source,
        tracker=tracker,
        zone_engine=engine,
        inference_fps=args.fps,
    )

    writer: cv2.VideoWriter | None = None
    display_enabled = not args.no_display

    def handle_event(event: IntrusionEvent, _raw, _annotated) -> None:
        print(
            f"[INTRUSION] time={event.detected_at.isoformat()} "
            f"zone={event.zone_name} ({event.zone_id}) "
            f"severity={event.severity} track_id={event.track_id} "
            f"conf={event.confidence:.2f} dwell={event.dwell_seconds:.2f}s"
        )

    def handle_frame(annotated, _tracks, _events) -> bool:
        nonlocal writer, display_enabled
        if args.output:
            if writer is None:
                h, w = annotated.shape[:2]
                fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                writer = cv2.VideoWriter(args.output, fourcc, args.fps, (w, h))
            writer.write(annotated)

        if display_enabled:
            try:
                cv2.imshow("Sentrix AI - Intruder Detector Demo", annotated)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    return False
            except cv2.error:
                display_enabled = False
        return True

    try:
        processed = worker.run(on_event=handle_event, on_frame=handle_frame)
        print(f"Finished processing {processed} frames.")
    finally:
        if writer is not None:
            writer.release()
        if display_enabled:
            try:
                cv2.destroyAllWindows()
            except cv2.error:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
