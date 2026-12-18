from dataclasses import dataclass
from typing import Any

from app.workers.detector import PersonDetector, select_device


@dataclass(frozen=True)
class TrackedPerson:
    """Tracked person detection with a persistent ByteTrack ID."""

    track_id: int
    bbox: tuple[float, float, float, float]  # (x1, y1, x2, y2)
    confidence: float

    @property
    def bottom_center(self) -> tuple[float, float]:
        """Return the bottom-center (x, y) point of the bounding box."""
        x1, _, x2, y2 = self.bbox
        return ((x1 + x2) / 2.0, y2)


class PersonTracker:
    """Ultralytics ByteTrack integration producing persistent person track IDs."""

    def __init__(
        self,
        detector: PersonDetector | None = None,
        model_path: str = "yolov8n.pt",
        confidence_threshold: float = 0.5,
        device: str | None = None,
        tracker_config: str = "bytetrack.yaml",
    ) -> None:
        self.detector = detector or PersonDetector(
            model_path=model_path,
            confidence_threshold=confidence_threshold,
            device=select_device(device),
        )
        self.tracker_config = tracker_config

    def track(
        self,
        frame: Any,
        confidence_threshold: float | None = None,
    ) -> list[TrackedPerson]:
        """Detect and track people in a frame using ByteTrack."""
        conf = (
            self.detector.confidence_threshold
            if confidence_threshold is None
            else confidence_threshold
        )
        results = self.detector.model.track(
            source=frame,
            persist=True,
            tracker=self.tracker_config,
            classes=[PersonDetector.PERSON_CLASS_ID],
            conf=conf,
            device=self.detector.device,
            verbose=False,
        )
        tracks: list[TrackedPerson] = []
        if not results:
            return tracks

        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0 or boxes.id is None:
            return tracks

        xyxy_list = boxes.xyxy.tolist()
        conf_list = boxes.conf.tolist()
        id_list = boxes.id.tolist()
        cls_list = boxes.cls.tolist() if boxes.cls is not None else [0] * len(id_list)

        for xyxy, score, tid, cls_id in zip(xyxy_list, conf_list, id_list, cls_list):
            if int(cls_id) != PersonDetector.PERSON_CLASS_ID or float(score) < conf:
                continue
            x1, y1, x2, y2 = (float(xyxy[0]), float(xyxy[1]), float(xyxy[2]), float(xyxy[3]))
            tracks.append(
                TrackedPerson(
                    track_id=int(tid),
                    bbox=(x1, y1, x2, y2),
                    confidence=float(score),
                )
            )
        return tracks
