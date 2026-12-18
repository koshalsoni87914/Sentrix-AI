import asyncio
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

import cv2
import numpy as np

from app.core.config import ROOT_DIR
from app.core.local_demo import MotionPersonTracker
from app.workers.stream_worker import annotate_frame
from app.workers.zone_engine import ZoneConfig, ZoneEngine

WIDTH = 1280
HEIGHT = 720
FPS = 10


@dataclass(frozen=True)
class DemoScene:
    key: str
    step_label: str
    title: str
    narration: str
    bullets: list[str]
    accent_bgr: tuple[int, int, int]


SCENES: list[DemoScene] = [
    DemoScene(
        key="auth",
        step_label="OPERATION 1 / 6",
        title="Authentication & Role-Based Access Control",
        narration=(
            "Operation one: authentication and role-based access control. "
            "Signing into Sentrix A I with bcrypt password verification and signed J W T tokens."
        ),
        bullets=[
            "POST /api/v1/auth/login -> Access + Refresh JWT issued",
            "Login rate limiter active (429 after 5 failed attempts)",
            "Roles enforced: Admin, Security Operator, Viewer",
        ],
        accent_bgr=(248, 189, 56),
    ),
    DemoScene(
        key="camera",
        step_label="OPERATION 2 / 6",
        title="Camera Onboarding & Fernet Encryption",
        narration=(
            "Operation two: camera management. Adding Sample Entrance Cam, "
            "encrypting its stream URL at rest with Fernet, and testing Open C V connectivity."
        ),
        bullets=[
            "POST /api/v1/cameras -> Stream URL encrypted at rest",
            "POST /api/v1/cameras/{id}/test-connection -> OK (640x360)",
            "Camera worker online and streaming health metrics",
        ],
        accent_bgr=(212, 182, 6),
    ),
    DemoScene(
        key="zone",
        step_label="OPERATION 3 / 6",
        title="Restricted Zone Polygon Configuration",
        narration=(
            "Operation three: restricted zone setup. Drawing a normalized polygon overlay "
            "on the camera snapshot with high severity and a two-second dwell threshold."
        ),
        bullets=[
            "POST /api/v1/zones -> Restricted Loading Bay",
            "Normalized polygon: [0.35, 0.25] to [0.75, 0.85]",
            "Severity: HIGH  |  Schedule: 24/7  |  Dwell: 2 seconds",
        ],
        accent_bgr=(0, 165, 255),
    ),
    DemoScene(
        key="detect",
        step_label="OPERATION 4 / 6",
        title="Live Person Detection, Tracking & Intrusion Trigger",
        narration=(
            "Operation four: real-time detection and tracking. Detecting the person, "
            "assigning persistent track I D one, and triggering an intrusion alert once dwell exceeds threshold."
        ),
        bullets=[
            "Bottom-center bounding box point tested via Shapely",
            "One alert per track entry with 60-second cooldown",
        ],
        accent_bgr=(63, 63, 244),
    ),
    DemoScene(
        key="notify",
        step_label="OPERATION 5 / 6",
        title="Snapshot Storage, WebSockets & Alert Delivery",
        narration=(
            "Operation five: evidence capture and real-time alerting. "
            "Saving raw and annotated snapshots, pushing over WebSockets, and sending Telegram and email alerts."
        ),
        bullets=[
            "Snapshots saved -> raw.jpg & annotated.jpg",
            "WS /ws/alerts -> Live dashboard toast & voice alert",
            "Notifier -> Telegram photo + SMTP email with attachment",
        ],
        accent_bgr=(129, 185, 16),
    ),
    DemoScene(
        key="ack",
        step_label="OPERATION 6 / 6",
        title="Operator Acknowledge, Audit Log & CSV Export",
        narration=(
            "Operation six: operator response and audit trail. "
            "Acknowledging the intrusion alert, logging every action, and exporting the report to C S V."
        ),
        bullets=[
            "PATCH /api/v1/events/{id} -> Status: ACKNOWLEDGED",
            "GET /api/v1/logs -> Full audit history recorded",
            "GET /api/v1/events/export.csv -> Compliance CSV exported",
        ],
        accent_bgr=(248, 189, 56),
    ),
]


async def _synthesize_edge_tts(text: str, out_mp3: Path, voice: str = "en-US-AriaNeural") -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, voice=voice)
    await communicate.save(str(out_mp3))


def _synthesize_windows_sapi(text: str, out_wav: Path) -> None:
    escaped = text.replace("'", "''")
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{str(out_wav).replace(chr(39), chr(39)*2)}'); "
        f"$s.Speak('{escaped}'); "
        "$s.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], check=True)


def synthesize_audio_segment(text: str, out_wav: Path, ffmpeg_exe: str) -> float:
    """Synthesize AI voice narration to WAV and return its duration in seconds."""
    mp3_path = out_wav.with_suffix(".mp3")
    try:
        asyncio.run(_synthesize_edge_tts(text, mp3_path))
        subprocess.run(
            [ffmpeg_exe, "-y", "-i", str(mp3_path), "-ar", "44100", "-ac", "1", str(out_wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        _synthesize_windows_sapi(text, out_wav)
        if out_wav.exists():
            normalized = out_wav.with_name(f"norm_{out_wav.name}")
            subprocess.run(
                [ffmpeg_exe, "-y", "-i", str(out_wav), "-ar", "44100", "-ac", "1", str(normalized)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            shutil.move(str(normalized), str(out_wav))

    with wave.open(str(out_wav), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def _draw_wrapped_text(
    img: np.ndarray,
    text: str,
    origin: tuple[int, int],
    max_width: int,
    font_scale: float,
    color: tuple[int, int, int],
    thickness: int = 1,
    line_height: int = 28,
) -> None:
    words = text.split()
    lines: list[str] = []
    current = ""
    for w in words:
        candidate = f"{current} {w}".strip()
        (tw, _), _ = cv2.getTextSize(candidate, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)
        if tw <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = w
    if current:
        lines.append(current)

    x, y = origin
    for idx, line in enumerate(lines):
        cv2.putText(
            img,
            line,
            (x, y + idx * line_height),
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            color,
            thickness,
            cv2.LINE_AA,
        )


def _render_scene_frame(
    scene: DemoScene,
    frame_idx: int,
    total_frames: int,
    cam_preview: np.ndarray,
) -> np.ndarray:
    canvas = np.full((HEIGHT, WIDTH, 3), (15, 23, 42), dtype=np.uint8)

    # Top header bar
    cv2.rectangle(canvas, (0, 0), (WIDTH, 68), (23, 32, 51), -1)
    cv2.line(canvas, (0, 68), (WIDTH, 68), (51, 65, 85), 2)
    cv2.putText(canvas, "SENTRIX AI  |  AI-BASED INTRUDER DETECTOR", (32, 43), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (241, 245, 249), 2, cv2.LINE_AA)
    cv2.putText(canvas, scene.step_label, (WIDTH - 270, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.65, scene.accent_bgr, 2, cv2.LINE_AA)

    # Left panel: Operation details
    cv2.rectangle(canvas, (32, 96), (600, 560), (20, 29, 47), -1)
    cv2.rectangle(canvas, (32, 96), (600, 560), (51, 65, 85), 2)
    _draw_wrapped_text(canvas, scene.title, (56, 145), 515, 0.85, (248, 250, 252), 2, 34)

    y_cursor = 240
    for bullet in scene.bullets:
        cv2.circle(canvas, (64, y_cursor - 6), 5, scene.accent_bgr, -1)
        _draw_wrapped_text(canvas, bullet, (82, y_cursor), 495, 0.56, (203, 213, 225), 1, 26)
        y_cursor += 68

    # Right panel: Live annotated camera preview
    cv2.rectangle(canvas, (628, 96), (WIDTH - 32, 560), (2, 6, 23), -1)
    cv2.rectangle(canvas, (628, 96), (WIDTH - 32, 560), scene.accent_bgr, 2)
    resized = cv2.resize(cam_preview, (588, 331))
    canvas[132 : 132 + 331, 644 : 644 + 588] = resized
    cv2.putText(canvas, "LIVE FEED: Sample Entrance Cam", (646, 122), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (148, 163, 184), 1, cv2.LINE_AA)
    cv2.putText(
        canvas,
        f"Progress: {int(((frame_idx + 1) / max(1, total_frames)) * 100)}%",
        (646, 515),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (148, 163, 184),
        1,
        cv2.LINE_AA,
    )

    # Bottom narration caption bar
    cv2.rectangle(canvas, (32, 584), (WIDTH - 32, 692), (17, 24, 39), -1)
    cv2.rectangle(canvas, (32, 584), (WIDTH - 32, 692), (51, 65, 85), 1)
    cv2.putText(canvas, "AI VOICE NARRATION", (52, 610), cv2.FONT_HERSHEY_SIMPLEX, 0.48, scene.accent_bgr, 1, cv2.LINE_AA)
    _draw_wrapped_text(canvas, scene.narration, (52, 640), WIDTH - 104, 0.56, (226, 232, 240), 1, 26)

    return canvas


def build_narrated_demo_video(output_path: Path | None = None) -> Path:
    """Generate an HD demo walkthrough video with AI-generated voiceover for every operation."""
    import imageio_ffmpeg

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    target_mp4 = output_path or (ROOT_DIR / "sample_videos" / "sentrix_demo_narrated.mp4")
    target_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Load synthetic camera frames from demo.avi
    demo_avi = ROOT_DIR / "sample_videos" / "demo.avi"
    cap = cv2.VideoCapture(str(demo_avi))
    raw_frames: list[np.ndarray] = []
    while cap.isOpened():
        ok, frm = cap.read()
        if not ok or frm is None:
            break
        raw_frames.append(frm)
    cap.release()
    if not raw_frames:
        raise RuntimeError(f"No frames read from {demo_avi}")

    tracker = MotionPersonTracker()
    zone_cfg = ZoneConfig(
        id="demo-zone",
        name="Restricted Loading Bay",
        polygon=[[0.35, 0.25], [0.75, 0.25], [0.75, 0.85], [0.35, 0.85]],
        severity="high",
        dwell_seconds=1.5,
        is_enabled=True,
    )
    engine = ZoneEngine([zone_cfg], cooldown_seconds=60.0)

    annotated_frames: list[np.ndarray] = []
    for idx, frm in enumerate(raw_frames):
        h, w = frm.shape[:2]
        tracks = tracker.track(frm)
        events = engine.evaluate(tracks, w, h, timestamp=idx * 0.2)
        annotated_frames.append(annotate_frame(frm, tracks, engine, events))

    with tempfile.TemporaryDirectory() as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        silent_avi = tmp_dir / "silent.avi"
        writer = cv2.VideoWriter(
            str(silent_avi),
            cv2.VideoWriter_fourcc(*"MJPG"),
            float(FPS),
            (WIDTH, HEIGHT),
        )
        if not writer.isOpened():
            raise RuntimeError("Failed to create temporary video writer")

        wav_segments: list[Path] = []
        try:
            for idx, scene in enumerate(SCENES):
                seg_wav = tmp_dir / f"scene_{idx}.wav"
                duration_s = synthesize_audio_segment(scene.narration, seg_wav, ffmpeg_exe)
                padded_s = duration_s + 0.6
                frame_count = max(15, int(round(padded_s * FPS)))

                # Pad audio with silence to match exact frame count duration
                padded_wav = tmp_dir / f"scene_{idx}_padded.wav"
                exact_dur = frame_count / float(FPS)
                subprocess.run(
                    [
                        ffmpeg_exe,
                        "-y",
                        "-i",
                        str(seg_wav),
                        "-af",
                        f"apad=whole_dur={exact_dur:.3f}",
                        "-t",
                        f"{exact_dur:.3f}",
                        str(padded_wav),
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                wav_segments.append(padded_wav)

                for f_i in range(frame_count):
                    if scene.key in ("auth", "camera"):
                        preview = raw_frames[min(f_i % len(raw_frames), 4)]
                    elif scene.key == "zone":
                        preview = annotate_frame(raw_frames[0], [], engine, [])
                    else:
                        preview = annotated_frames[min(f_i % len(annotated_frames), len(annotated_frames) - 1)]
                    writer.write(_render_scene_frame(scene, f_i, frame_count, preview))
        finally:
            writer.release()

        concat_txt = tmp_dir / "concat.txt"
        concat_txt.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in wav_segments),
            encoding="utf-8",
        )
        merged_wav = tmp_dir / "narration.wav"
        subprocess.run(
            [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(merged_wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(silent_avi),
                "-i",
                str(merged_wav),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-shortest",
                str(target_mp4),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    return target_mp4


if __name__ == "__main__":
    out = build_narrated_demo_video()
    print(f"Narrated demo video generated: {out} ({out.stat().st_size} bytes)")
