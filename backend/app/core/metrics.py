from prometheus_client import Counter, Gauge, Histogram

CAMERA_FPS = Gauge(
    "sentrix_camera_fps",
    "Current measured frames per second per camera",
    ["camera_id", "camera_name"],
)

CAMERA_STREAM_STATUS = Gauge(
    "sentrix_camera_stream_status",
    "Camera stream status (1 = online, 0 = offline)",
    ["camera_id", "camera_name"],
)

INFERENCE_LATENCY_SECONDS = Histogram(
    "sentrix_inference_latency_seconds",
    "Per-frame detection, tracking, and zone evaluation latency in seconds",
    ["camera_id", "camera_name"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

EVENTS_CREATED_TOTAL = Counter(
    "sentrix_events_created_total",
    "Total intrusion events created",
    ["camera_id", "camera_name", "severity"],
)

ALERT_DELIVERIES_TOTAL = Counter(
    "sentrix_alert_deliveries_total",
    "Total outbound alert deliveries by channel and outcome",
    ["channel", "status"],
)
