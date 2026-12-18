from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Detection:
    """Single detected person bounding box in pixel coordinates."""

    bbox: tuple[float, float, float, float]  # (x1, y1, x2, y2)
    confidence: float
    class_id: int = 0


def select_device(preferred: str | None = None) -> str:
    """Auto-select CUDA GPU when available, otherwise fall back to CPU."""
    if preferred:
        return preferred
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


class PersonDetector:
    """Ultralytics YOLO wrapper restricted to COCO class `person` (class 0)."""

    PERSON_CLASS_ID = 0

    def __init__(
        self,
        model_path: str = "yolov8n.pt",
        confidence_threshold: float = 0.5,
        device: str | None = None,
        model: Any | None = None,
    ) -> None:
        self.model_path = model_path
        self.confidence_threshold = confidence_threshold
        self.device = select_device(device)
        self._model = model

    @property
    def model(self) -> Any:
        """Lazily load the Ultralytics YOLO model."""
        if self._model is None:
            from ultralytics import YOLO

            self._model = YOLO(self.model_path)
        return self._model

    def detect(self, frame: Any, confidence_threshold: float | None = None) -> list[Detection]:
        """Run YOLO person detection on a single BGR frame."""
        conf = self.confidence_threshold if confidence_threshold is None else confidence_threshold
        results = self.model.predict(
            source=frame,
            classes=[self.PERSON_CLASS_ID],
            conf=conf,
            device=self.device,
            verbose=False,
        )
        detections: list[Detection] = []
        if not results:
            return detections

        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return detections

        xyxy_list = boxes.xyxy.tolist()
        conf_list = boxes.conf.tolist()
        cls_list = boxes.cls.tolist()
        for xyxy, score, cls_id in zip(xyxy_list, conf_list, cls_list):
            if int(cls_id) != self.PERSON_CLASS_ID or float(score) < conf:
                continue
            x1, y1, x2, y2 = (float(xyxy[0]), float(xyxy[1]), float(xyxy[2]), float(xyxy[3]))
            detections.append(Detection(bbox=(x1, y1, x2, y2), confidence=float(score)))
        return detections
