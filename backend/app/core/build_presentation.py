import argparse
import io
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas

from app.core.config import ROOT_DIR

DEFAULT_TEMPLATE_PDF = Path(
    r"C:\Users\user\.gemini\antigravity\brain\3540e020-16e6-4d17-b04b-61def704b49b\.user_uploaded\media_1797604237495_47ebd972.pdf"
)
DEFAULT_OUTPUT_PDF = ROOT_DIR / "AI-Based-Intruder-Detector-Exnova.pdf"

FONT_BOLD = r"C:\Windows\Fonts\segoeuib.ttf"
FONT_SEMIBOLD = r"C:\Windows\Fonts\seguisb.ttf"
FONT_REG = r"C:\Windows\Fonts\segoeui.ttf"
FONT_MONO = r"C:\Windows\Fonts\consolab.ttf"

# Fallbacks if segoeui semibold isn't present
if not Path(FONT_SEMIBOLD).exists():
    FONT_SEMIBOLD = FONT_BOLD

GITHUB_URL = "https://github.com/koshalsoni87914/Sentrix-AI"
DEMO_VIDEO_URL = "https://github.com/koshalsoni87914/Sentrix-AI/blob/main/sample_videos/sentrix_demo_narrated.mp4"


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def _inpaint_bright_text(img_rgb: np.ndarray, x1: int, y1: int, x2: int, y2: int, thresh: int = 125) -> np.ndarray:
    """Seamlessly remove bright placeholder text in a region while preserving dark-green paper texture."""
    out = img_rgb.copy()
    roi = out[y1:y2, x1:x2]
    gray = cv2.cvtColor(roi, cv2.COLOR_RGB2GRAY)
    mask = ((gray > thresh).astype(np.uint8)) * 255
    mask = cv2.dilate(mask, np.ones((11, 11), dtype=np.uint8), iterations=1)
    bgr_roi = cv2.cvtColor(roi, cv2.COLOR_RGB2BGR)
    repaired = cv2.inpaint(bgr_roi, mask, inpaintRadius=7, flags=cv2.INPAINT_TELEA)
    out[y1:y2, x1:x2] = cv2.cvtColor(repaired, cv2.COLOR_BGR2RGB)
    return out


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), cand, font=font)
        if (bbox[2] - bbox[0]) <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _draw_card(
    base: Image.Image,
    box: tuple[int, int, int, int],
    *,
    title: str,
    body_items: list[str] | str,
    accent_rgb: tuple[int, int, int] = (110, 231, 183),
    title_size: int = 56,
    body_size: int = 41,
    tag: str | None = None,
) -> None:
    """Draw a translucent dark-green security card preserving template texture underneath."""
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    x1, y1, x2, y2 = box

    od.rounded_rectangle([x1, y1, x2, y2], radius=28, fill=(8, 28, 19, 192), outline=(*accent_rgb, 110), width=3)
    # Left accent bar
    od.rounded_rectangle([x1 + 18, y1 + 28, x1 + 30, y2 - 28], radius=6, fill=(*accent_rgb, 230))
    base.alpha_composite(overlay)

    draw = ImageDraw.Draw(base)
    pad_x = x1 + 60
    max_w = (x2 - x1) - 104
    cur_y = y1 + 38

    if tag:
        tag_f = _font(FONT_MONO, 30)
        draw.text((pad_x, cur_y), tag.upper(), font=tag_f, fill=accent_rgb)
        cur_y += 46

    title_f = _font(FONT_BOLD, title_size)
    for line in _wrap_lines(draw, title, title_f, max_w):
        draw.text((pad_x, cur_y), line, font=title_f, fill=(248, 250, 252))
        cur_y += int(title_size * 1.24)

    cur_y += 14
    body_f = _font(FONT_REG, body_size)
    items = [body_items] if isinstance(body_items, str) else body_items
    for item in items:
        prefix = "• " if isinstance(body_items, list) else ""
        wrapped = _wrap_lines(draw, f"{prefix}{item}", body_f, max_w)
        for idx, line in enumerate(wrapped):
            x_off = pad_x if idx == 0 else pad_x + (26 if prefix else 0)
            draw.text((x_off, cur_y), line, font=body_f, fill=(214, 228, 220))
            cur_y += int(body_size * 1.32)
        cur_y += 10


def _compose_slide_01(bg_rgb: np.ndarray) -> Image.Image:
    # Remove "Project Title" and "Team name" placeholders seamlessly
    cleaned = _inpaint_bright_text(bg_rgb, 195, 1140, 1460, 1390, thresh=115)
    cleaned = _inpaint_bright_text(cleaned, 195, 1400, 900, 1555, thresh=115)
    img = Image.fromarray(cleaned).convert("RGBA")
    draw = ImageDraw.Draw(img)

    # Project Title (placed cleanly in original "Project Title" slot)
    f_title = _font(FONT_BOLD, 124)
    draw.text((224, 1175), "AI-Based Intruder Detector", font=f_title, fill=(236, 244, 239))

    # Team Name (placed cleanly in original "Team name" slot)
    f_team = _font(FONT_SEMIBOLD, 76)
    draw.text((228, 1410), "Team: Exnova  |  Sentrix AI", font=f_team, fill=(167, 243, 208))

    # Solo Member inside 1st template box (x=175..760, y=1690..1935)
    f_member = _font(FONT_BOLD, 56)
    f_role = _font(FONT_REG, 36)
    box_cx = (175 + 760) // 2
    mw = draw.textbbox((0, 0), "Koshal Soni", font=f_member)
    rw = draw.textbbox((0, 0), "Solo Builder", font=f_role)
    draw.text((box_cx - (mw[2] - mw[0]) // 2, 1758), "Koshal Soni", font=f_member, fill=(248, 250, 252))
    draw.text((box_cx - (rw[2] - rw[0]) // 2, 1836), "Solo Builder", font=f_role, fill=(167, 243, 208))

    return img


def _compose_slide_02(bg_rgb: np.ndarray) -> Image.Image:
    """01 PROBLEM STATEMENT"""
    img = Image.fromarray(bg_rgb).convert("RGBA")
    _draw_card(
        img,
        (240, 810, 1300, 1420),
        tag="Challenge 01",
        title="Screen Fatigue & Blind Spots",
        body_items=[
            "Security operators must watch dozens of CCTV screens at once.",
            "Human focus drops sharply after 20 minutes, leaving critical zones unmonitored.",
        ],
        accent_rgb=(248, 113, 113),
    )
    _draw_card(
        img,
        (1370, 810, 2470, 1420),
        tag="Challenge 02",
        title="Delayed Threat Response",
        body_items=[
            "Unauthorized entry into server rooms, docks, or perimeters is noticed too late.",
            "Reviewing hours of archived footage slows down incident investigation.",
        ],
        accent_rgb=(251, 191, 36),
    )
    _draw_card(
        img,
        (2540, 810, 3600, 1420),
        tag="Challenge 03",
        title="Motion-Sensor Noise",
        body_items=[
            "Pixel-motion alarms trigger constantly on shadows, headlights, and animals.",
            "High false-positive rates cause alert fatigue among response teams.",
        ],
        accent_rgb=(110, 231, 183),
    )
    _draw_card(
        img,
        (240, 1490, 3600, 1890),
        tag="Mission Objective",
        title="Continuous Automated Surveillance Without Human Attention",
        body_items="Monitor every configured RTSP/CCTV camera 24/7, detect human entry into user-defined restricted zones, verify dwell time, and dispatch snapshot alerts to dashboards, Telegram, and email within seconds.",
        accent_rgb=(56, 189, 248),
        title_size=54,
        body_size=42,
    )
    return img


def _compose_slide_03(bg_rgb: np.ndarray) -> Image.Image:
    """02 PROPOSED SOLUTION"""
    img = Image.fromarray(bg_rgb).convert("RGBA")
    _draw_card(
        img,
        (240, 800, 1860, 1320),
        tag="Pillar 01",
        title="Real-Time Vision & Tracking",
        body_items=[
            "OpenCV captures RTSP streams or video files, dropping stale frames for low latency.",
            "YOLOv8 person-only detection + ByteTrack assigns persistent track IDs (GPU + CPU fallback).",
        ],
        accent_rgb=(110, 231, 183),
    )
    _draw_card(
        img,
        (1960, 800, 3600, 1320),
        tag="Pillar 02",
        title="Interactive Polygon Zone Engine",
        body_items=[
            "Admins draw normalized [0-1] polygons directly on a live camera snapshot canvas.",
            "Supports severity levels, active schedules (e.g. 22:00-06:00 or 24/7), dwell timers, and 60s cooldowns.",
        ],
        accent_rgb=(251, 191, 36),
    )
    _draw_card(
        img,
        (240, 1390, 1860, 1910),
        tag="Pillar 03",
        title="Instant Evidence & Multi-Channel Alerts",
        body_items=[
            "Saves raw + annotated JPEG snapshots to MinIO S3 (30-day automated retention).",
            "Broadcasts via WebSockets (<3s) and delivers Telegram photos + SMTP email attachments.",
        ],
        accent_rgb=(56, 189, 248),
    )
    _draw_card(
        img,
        (1960, 1390, 3600, 1910),
        tag="Pillar 04",
        title="RBAC Security Console & Audit Trail",
        body_items=[
            "React + TypeScript console with Admin, Security Operator, and Viewer role enforcement.",
            "Filterable alert workflow (acknowledge, resolve, false positive), Activity Logs, and CSV export.",
        ],
        accent_rgb=(167, 139, 250),
    )
    return img


def _compose_slide_04(bg_rgb: np.ndarray) -> Image.Image:
    """03 DATASET INFORMATION"""
    img = Image.fromarray(bg_rgb).convert("RGBA")
    _draw_card(
        img,
        (240, 800, 1860, 1330),
        tag="Pre-Trained Detection Backbone",
        title="MS COCO Person Class (YOLOv8n)",
        body_items=[
            "Uses Ultralytics yolov8n.pt trained on MS COCO (80 object classes).",
            "Inference strictly filters to Class 0 (person) above configurable confidence (default 0.50) — zero facial recognition.",
        ],
        accent_rgb=(110, 231, 183),
    )
    _draw_card(
        img,
        (1960, 800, 3600, 1330),
        tag="Multi-Object Association",
        title="ByteTrack Temporal Data",
        body_items=[
            "Associates bounding boxes across consecutive frames via IoU and Kalman motion state.",
            "Maintains stable track IDs so one intruder produces exactly one alert per zone entry.",
        ],
        accent_rgb=(56, 189, 248),
    )
    _draw_card(
        img,
        (240, 1400, 1860, 1910),
        tag="Custom Evaluation & Demo Video",
        title="Synthetic CCTV & Zone Dataset",
        body_items=[
            "Custom MJPG test sequences (640x360, 30 frames) simulating restricted loading-bay entry.",
            "Paired with normalized polygon JSON schedules and OpenCV contour fallback for CPU-only verification.",
        ],
        accent_rgb=(251, 191, 36),
    )
    _draw_card(
        img,
        (1960, 1400, 3600, 1910),
        tag="Runtime Evidence Store",
        title="PostgreSQL Metadata + MinIO S3 Images",
        body_items=[
            "Relational schema: users, cameras (Fernet-encrypted URLs), zones, events, activity_logs, notification_settings.",
            "Raw & annotated JPEG pairs stored in MinIO; keys indexed in Postgres with 30-day retention.",
        ],
        accent_rgb=(248, 113, 113),
    )
    return img


def _compose_slide_05(bg_rgb: np.ndarray) -> Image.Image:
    """04 AI / ML APPROACH"""
    img = Image.fromarray(bg_rgb).convert("RGBA")
    steps = [
        ("01", "Stream Ingest", "OpenCV VideoCapture reads latest RTSP/file frames at target FPS with exponential-backoff auto-reconnect.", (56, 189, 248)),
        ("02", "YOLOv8 Detect", "Detects person bounding boxes above threshold (0.5) on CUDA GPU with automatic CPU fallback.", (110, 231, 183)),
        ("03", "ByteTrack ID", "Assigns persistent track IDs across frames to prevent duplicate alert spam.", (251, 191, 36)),
        ("04", "Polygon & Dwell", "Tests bottom-center (x1+x2)/2, y2 via Shapely covers(); fires when dwell > threshold & cooldown passed.", (248, 113, 113)),
        ("05", "Alert & Evidence", "Uploads raw + annotated JPEGs, inserts Event + ActivityLog, pushes WS /ws/alerts & Telegram/SMTP.", (167, 139, 250)),
    ]
    x = 220
    w = 640
    gap = 45
    for num, title, desc, accent in steps:
        _draw_card(
            img,
            (x, 820, x + w, 1520),
            tag=f"Stage {num}",
            title=title,
            body_items=desc,
            accent_rgb=accent,
            title_size=48,
            body_size=37,
        )
        x += w + gap

    _draw_card(
        img,
        (220, 1590, 3600, 1910),
        tag="Privacy & False-Positive Reduction",
        title="Why Bottom-Center Geometry + Dwell Threshold?",
        body_items="Testing the foot-level bottom-center point against active scheduled polygons prevents upper-body perspective false triggers, while per-(track_id, zone_id) dwell timers and 60s cooldowns eliminate transient shadow or pass-by alerts without storing biometric identities.",
        accent_rgb=(110, 231, 183),
        title_size=48,
        body_size=38,
    )
    return img


def _compose_slide_06(bg_rgb: np.ndarray) -> Image.Image:
    """05 TECHNICAL IMPLEMENTATION"""
    img = Image.fromarray(bg_rgb).convert("RGBA")
    _draw_card(
        img,
        (240, 800, 1860, 1330),
        tag="Backend & AI Pipeline",
        title="FastAPI + OpenCV + YOLOv8 + SQLAlchemy",
        body_items=[
            "Python 3.12, FastAPI REST + WebSockets, SQLAlchemy 2.0 + Alembic migrations, PostgreSQL 16.",
            "CameraManager spawns isolated StreamWorkers per enabled camera and updates live FPS & health.",
        ],
        accent_rgb=(110, 231, 183),
    )
    _draw_card(
        img,
        (1960, 800, 3600, 1330),
        tag="Frontend Console",
        title="React 19 + TypeScript + Tailwind CSS",
        body_items=[
            "Zustand state, Axios with automatic JWT refresh, responsive dark security-console UI.",
            "HTML5 Canvas interactive zone editor, live /ws/camera/{id} viewer, and EN+HI voice narrator.",
        ],
        accent_rgb=(56, 189, 248),
    )
    _draw_card(
        img,
        (240, 1400, 1860, 1910),
        tag="Storage, Alerts & Security",
        title="MinIO S3 + JWT RBAC + Fernet + Notifier",
        body_items=[
            "Fernet-encrypted camera RTSP URLs, bcrypt passwords, login rate limiter (429), strict CORS.",
            "Async EventBus + retry-backoff Telegram Bot API & SMTP email attachments + retention scheduler.",
        ],
        accent_rgb=(251, 191, 36),
    )
    _draw_card(
        img,
        (1960, 1400, 3600, 1910),
        tag="Production Ops",
        title="Docker Compose + Nginx + Prometheus + Grafana",
        body_items=[
            "7-service Compose stack: postgres, minio, backend, frontend, nginx, prometheus, grafana.",
            "Nginx proxies REST, SPA, and WebSockets (TLS-ready); Grafana provisions 5 live metric panels.",
        ],
        accent_rgb=(248, 113, 113),
    )
    return img


def _compose_slide_07(bg_rgb: np.ndarray) -> Image.Image:
    """06 RESULTS & EVALUATION"""
    img = Image.fromarray(bg_rgb).convert("RGBA")
    _draw_card(
        img,
        (240, 800, 1310, 1340),
        tag="Automated Verification",
        title="27 / 27 Pytest Suites Passing",
        body_items=[
            "Covers JWT/RBAC, Fernet encryption, polygon validation, dwell & cooldowns, retention, and E2E flow.",
            "TypeScript strict build (122 modules) compiles cleanly with zero errors.",
        ],
        accent_rgb=(110, 231, 183),
    )
    _draw_card(
        img,
        (1380, 800, 2460, 1340),
        tag="Measured Benchmark",
        title="467.23 FPS Non-ML Overhead",
        body_items=[
            "On 640x360 sample video (30 frames): 0.0642s total pipeline processing.",
            "Average JPEG encoding latency: 0.64 ms per frame — YOLO inference is the sole compute bound.",
        ],
        accent_rgb=(56, 189, 248),
    )
    _draw_card(
        img,
        (2530, 800, 3600, 1340),
        tag="Bandwidth Optimization",
        title="Subscriber-Gated Live Stream",
        body_items=[
            "0 JPEG encodes performed when no viewer is subscribed to WS /ws/camera/{id}.",
            "Throttled to configurable 8 FPS & 75% JPEG quality when operators monitor live feeds.",
        ],
        accent_rgb=(251, 191, 36),
    )
    _draw_card(
        img,
        (240, 1410, 3600, 1910),
        tag="End-to-End Acceptance Verification",
        title="Complete Closed-Loop Security Workflow Verified",
        body_items="Sample video ingest -> person intrusion detected -> raw & annotated JPEG evidence uploaded -> WebSocket /ws/alerts live push -> mocked Telegram & SMTP delivery with retry backoff -> Operator acknowledgement with notes -> CSV audit export & Viewer 403 enforcement verified.",
        accent_rgb=(167, 139, 250),
        title_size=50,
        body_size=40,
    )
    return img


def _compose_slide_08(bg_rgb: np.ndarray) -> Image.Image:
    """07 PRACTICAL APPLICATION"""
    img = Image.fromarray(bg_rgb).convert("RGBA")
    _draw_card(
        img,
        (240, 810, 1860, 1320),
        tag="Logistics & Industry",
        title="Warehouses & Loading Bays",
        body_items=[
            "Guard high-value inventory docks after hours using scheduled zones (22:00-06:00).",
            "Send instant annotated Telegram photos to on-duty guards with zero screen watching.",
        ],
        accent_rgb=(251, 191, 36),
    )
    _draw_card(
        img,
        (1960, 810, 3600, 1320),
        tag="Enterprise IT",
        title="Offices & Server Rooms",
        body_items=[
            "Monitor restricted server racks and executive wings with high-severity rules.",
            "Enforce operator acknowledgement notes and maintain a compliance-ready CSV audit log.",
        ],
        accent_rgb=(56, 189, 248),
    )
    _draw_card(
        img,
        (240, 1390, 1860, 1900),
        tag="Residential Security",
        title="Apartments & Gated Perimeters",
        body_items=[
            "Watch boundary walls, basements, and rooftops using existing RTSP CCTV cameras.",
            "Separate Admin configuration from Operator response and read-only Viewer access.",
        ],
        accent_rgb=(110, 231, 183),
    )
    _draw_card(
        img,
        (1960, 1390, 3600, 1900),
        tag="Education & Labs",
        title="Campuses & Research Facilities",
        body_items=[
            "Deploy on a single local server with one command (docker compose up --build).",
            "Track per-camera FPS, inference latency, and stream health live in Grafana.",
        ],
        accent_rgb=(248, 113, 113),
    )
    return img


def _compose_slide_09(bg_rgb: np.ndarray) -> Image.Image:
    """08 FUTURE SCOPE"""
    img = Image.fromarray(bg_rgb).convert("RGBA")
    _draw_card(
        img,
        (240, 810, 1860, 1320),
        tag="Vision Expansion",
        title="Behavior, Vehicles & PPE Detection",
        body_items=[
            "Extend beyond zone intrusion to loitering analytics, vehicle entry, and safety helmet/vest detection.",
            "Optional opt-in authorized-personnel allowlist with strict privacy governance.",
        ],
        accent_rgb=(110, 231, 183),
    )
    _draw_card(
        img,
        (1960, 810, 3600, 1320),
        tag="Rich Evidence",
        title="Pre/Post-Event Video Clip Recording",
        body_items=[
            "Capture 10-15 second buffered MP4 clips alongside raw and annotated still snapshots.",
            "Natural-language search over historical events and audit logs.",
        ],
        accent_rgb=(56, 189, 248),
    )
    _draw_card(
        img,
        (240, 1390, 1860, 1900),
        tag="Edge & Scale",
        title="Jetson Edge & Multi-Site Federation",
        body_items=[
            "Run TensorRT-accelerated workers on NVIDIA Jetson edge nodes near cameras.",
            "Multi-site, multi-tenant central command dashboards.",
        ],
        accent_rgb=(251, 191, 36),
    )
    _draw_card(
        img,
        (1960, 1390, 3600, 1900),
        tag="Mobile & Channels",
        title="Native Mobile Push, WhatsApp & SMS",
        body_items=[
            "Add WhatsApp Business, SMS gateways, and iOS/Android push notifications.",
            "One-tap acknowledge directly from mobile alert notifications.",
        ],
        accent_rgb=(167, 139, 250),
    )
    return img


def _compose_slide_10(bg_rgb: np.ndarray) -> Image.Image:
    """09 ACKNOWLEDGEMENTS"""
    img = Image.fromarray(bg_rgb).convert("RGBA")
    _draw_card(
        img,
        (240, 820, 1860, 1380),
        tag="Hackathon Organizers",
        title="GDG On Campus (NSEC) & Techno India Group",
        body_items=[
            "Sincere gratitude to Google Developer Group On Campus, Netaji Subhash Engineering College, and Techno India Group for hosting DOOMSNIGHT — ML SPRINT 2026.",
            "Thank you to the mentors and reviewers for encouraging practical, production-grade AI engineering.",
        ],
        accent_rgb=(251, 191, 36),
    )
    _draw_card(
        img,
        (1960, 820, 3600, 1380),
        tag="Open-Source Community",
        title="Core Frameworks & Tools",
        body_items=[
            "Ultralytics YOLOv8, ByteTrack, OpenCV, PyTorch, and Shapely for real-time computer vision and geometry.",
            "FastAPI, SQLAlchemy, PostgreSQL, MinIO, React, Tailwind CSS, Nginx, Prometheus, and Grafana.",
        ],
        accent_rgb=(110, 231, 183),
    )
    _draw_card(
        img,
        (240, 1450, 3600, 1890),
        tag="Team Exnova — Solo Submission",
        title="Koshal Soni — Sentrix AI (AI-Based Intruder Detector)",
        body_items="Designed, architected, implemented, tested, and documented end-to-end as a solo builder under Team Exnova for ML Sprint 2026.",
        accent_rgb=(56, 189, 248),
        title_size=52,
        body_size=40,
    )
    return img


def _compose_slide_11(bg_rgb: np.ndarray) -> Image.Image:
    """10 LINKS"""
    # Inpaint both placeholder lines cleanly while preserving 10 LINKS and THANK YOU.
    cleaned = _inpaint_bright_text(bg_rgb, 240, 990, 2200, 1180, thresh=145)
    cleaned = _inpaint_bright_text(cleaned, 240, 1270, 1800, 1470, thresh=145)
    img = Image.fromarray(cleaned).convert("RGBA")
    draw = ImageDraw.Draw(img)

    f_label = _font(FONT_BOLD, 74)
    f_url = _font(FONT_MONO, 52)
    f_sub = _font(FONT_REG, 40)

    draw.text((280, 985), "GitHub Repository:", font=f_label, fill=(248, 250, 252))
    draw.text((280, 1082), GITHUB_URL, font=f_url, fill=(110, 231, 183))

    draw.text((280, 1265), "Demo Video (English + Hindi):", font=f_label, fill=(248, 250, 252))
    draw.text((280, 1362), DEMO_VIDEO_URL, font=f_url, fill=(56, 189, 248))

    draw.text(
        (280, 1525),
        "Team Exnova  •  Koshal Soni  •  AI-Based Intruder Detector (Sentrix AI)",
        font=f_sub,
        fill=(203, 213, 225),
    )
    return img


COMPOSERS = [
    _compose_slide_01,
    _compose_slide_02,
    _compose_slide_03,
    _compose_slide_04,
    _compose_slide_05,
    _compose_slide_06,
    _compose_slide_07,
    _compose_slide_08,
    _compose_slide_09,
    _compose_slide_10,
    _compose_slide_11,
]


def _render_pdf(slides_rgb: list[Image.Image], output_pdf: Path, scale: float, page_w: float, page_h: float) -> int:
    """Render 11 slides into a ReportLab PDF and return file size in bytes."""
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    c = rl_canvas.Canvas(str(output_pdf), pagesize=(page_w, page_h), pageCompression=0)

    for idx, slide in enumerate(slides_rgb):
        if scale != 1.0:
            tw = int(round(slide.width * scale))
            th = int(round(slide.height * scale))
            frame = slide.resize((tw, th), Image.Resampling.LANCZOS)
        else:
            frame = slide

        # ReportLab embeds PIL images as zlib-compressed RGB FlateDecode streams
        c.drawImage(ImageReader(frame), 0, 0, width=page_w, height=page_h)

        # Add clickable hyperlinks on Slide 11
        if idx == 10:
            # Convert image y-coords (top-down 2160) to PDF y-coords (bottom-up page_h)
            c.linkURL(
                GITHUB_URL,
                (280 / 3840 * page_w, (2160 - 1155) / 2160 * page_h, 3100 / 3840 * page_w, (2160 - 1070) / 2160 * page_h),
                relative=0,
            )
            c.linkURL(
                DEMO_VIDEO_URL,
                (280 / 3840 * page_w, (2160 - 1435) / 2160 * page_h, 3550 / 3840 * page_w, (2160 - 1350) / 2160 * page_h),
                relative=0,
            )

        c.showPage()

    c.save()
    return output_pdf.stat().st_size


def build_presentation(
    template_pdf: Path = DEFAULT_TEMPLATE_PDF,
    output_pdf: Path = DEFAULT_OUTPUT_PDF,
    preview_dir: Path | None = None,
) -> Path:
    reader = PdfReader(str(template_pdf))
    if len(reader.pages) != 11:
        raise ValueError(f"Expected 11 template pages, got {len(reader.pages)}")

    box = reader.pages[0].mediabox
    page_w = float(box.width)
    page_h = float(box.height)

    slides_rgb: list[Image.Image] = []
    for idx, (page, composer) in enumerate(zip(reader.pages, COMPOSERS), start=1):
        raw_img = Image.open(io.BytesIO(page.images[0].data)).convert("RGB")
        composed_rgba = composer(np.array(raw_img))
        rgb = composed_rgba.convert("RGB")
        slides_rgb.append(rgb)

        if preview_dir is not None:
            preview_dir.mkdir(parents=True, exist_ok=True)
            rgb.resize((1280, 720), Image.Resampling.LANCZOS).save(preview_dir / f"preview_{idx:02d}.png")

    # Render at 4K first and tune scale cleanly if needed so final PDF is strictly 70-80 MB
    min_bytes = 70 * 1024 * 1024
    max_bytes = 80 * 1024 * 1024
    scale = 1.0
    size_bytes = _render_pdf(slides_rgb, output_pdf, scale=scale, page_w=page_w, page_h=page_h)
    print(f"Pass 1 (scale={scale:.3f}): {size_bytes / (1024 * 1024):.2f} MB")

    # Binary/proportional refinement within 3 passes if outside [70, 80] MB
    for attempt in range(4):
        if min_bytes <= size_bytes <= max_bytes:
            break
        target_mid = 75.0 * 1024 * 1024
        ratio = (target_mid / float(size_bytes)) ** 0.5
        scale = max(0.5, min(2.0, scale * ratio))
        size_bytes = _render_pdf(slides_rgb, output_pdf, scale=scale, page_w=page_w, page_h=page_h)
        print(f"Pass {attempt + 2} (scale={scale:.3f}): {size_bytes / (1024 * 1024):.2f} MB")

    return output_pdf


def main() -> int:
    parser = argparse.ArgumentParser(description="Build 11-slide PDF presentation from DOOMSNIGHT template.")
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE_PDF)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PDF)
    parser.add_argument("--preview-dir", type=Path, default=None)
    args = parser.parse_args()

    out = build_presentation(template_pdf=args.template, output_pdf=args.output, preview_dir=args.preview_dir)
    size_mb = out.stat().st_size / (1024 * 1024)
    print(f"Saved presentation PDF: {out} ({size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
