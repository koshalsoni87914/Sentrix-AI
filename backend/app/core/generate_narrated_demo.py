import argparse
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

ENGLISH_VOICE = "en-US-AvaMultilingualNeural"
HINDI_VOICE = "hi-IN-SwaraNeural"


@dataclass(frozen=True)
class DemoScene:
    key: str
    step_label: str
    title: str
    narration_en: str
    narration_hi: str
    caption_hi_roman: str
    bullets: list[str]
    accent_bgr: tuple[int, int, int]


SCENES: list[DemoScene] = [
    DemoScene(
        key="auth",
        step_label="OPERATION 1 / 6",
        title="Authentication & Role-Based Access Control",
        narration_en=(
            "Welcome to Sentrix AI. Let's walk through how the platform works. "
            "First, we sign in securely through role-based authentication, "
            "where passwords are verified with bcrypt and protected by login rate limiting."
        ),
        narration_hi=(
            "सेंट्रिक्स एआई में आपका स्वागत है। आइए देखते हैं कि यह पूरा सिस्टम कैसे काम करता है। "
            "सबसे पहले, हम सुरक्षित लॉगिन से शुरुआत करते हैं, जहाँ हर यूज़र को उसके रोल के हिसाब से ऐक्सेस मिलता है, "
            "और बार-बार गलत पासवर्ड डालने पर लॉगिन रेट लिमिटिंग सिस्टम को सुरक्षित रखती है।"
        ),
        caption_hi_roman=(
            "Sentrix AI mein aapka swagat hai. Sabse pehle secure role-based login hota hai, "
            "jahan bcrypt verification aur rate limiting system ko surakshit rakhti hai."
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
        narration_en=(
            "Next, an administrator adds a surveillance camera. "
            "The stream link is encrypted before it ever touches the database, "
            "and a quick connection test confirms the live video resolution."
        ),
        narration_hi=(
            "इसके बाद, एडमिन नया सीसीटीवी कैमरा जोड़ता है। "
            "कैमरे का स्ट्रीम लिंक डेटाबेस में सेव होने से पहले पूरी तरह एनक्रिप्ट हो जाता है, "
            "और कनेक्शन टेस्ट तुरंत वीडियो की क्वालिटी और रेज़ोल्यूशन कन्फर्म कर देता है।"
        ),
        caption_hi_roman=(
            "Iske baad admin naya camera add karta hai. Stream URL database mein encrypt hokar save hota hai, "
            "aur connection test turant live video resolution confirm karta hai."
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
        narration_en=(
            "Now we mark the restricted loading bay right on the camera snapshot. "
            "We set high severity, choose an active schedule, and give it a two-second dwell timer "
            "so brief pass-bys don't cause false alarms."
        ),
        narration_hi=(
            "अब हम कैमरे के स्नैपशॉट पर सीधे प्रतिबंधित एरिया का ज़ोन बनाते हैं। "
            "हम इसे हाई सेवेरिटी और दो सेकंड के ड्वेल टाइमर के साथ सेट करते हैं, "
            "ताकि कोई गलती से बाहर से गुज़रे तो बेवजह अलार्म न बजे।"
        ),
        caption_hi_roman=(
            "Ab hum camera snapshot par restricted loading bay zone draw karte hain. "
            "High severity aur 2 second ka dwell timer set kiya jata hai taaki false alarms na hon."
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
        narration_en=(
            "Here's the detection pipeline in action. As a person walks into the loading bay, "
            "our tracker locks onto them with a steady track ID. "
            "Once they stay inside longer than two seconds, an intrusion event fires automatically."
        ),
        narration_hi=(
            "अब देखिए लाइव डिटेक्शन। जैसे ही कोई व्यक्ति लोडिंग बे के अंदर आता है, "
            "ट्रैकर उसे एक पक्के ट्रैक आईडी से लॉक कर लेता है। "
            "और दो सेकंड से ज़्यादा रुकते ही, सिस्टम अपने आप इंट्रूज़न अलर्ट ट्रिगर कर देता है।"
        ),
        caption_hi_roman=(
            "Jaise hi koi vyakti restricted loading bay mein aata hai, tracker steady Track ID lock karta hai, "
            "aur 2 second se zyada rukte hi intrusion alert trigger ho jata hai."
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
        narration_en=(
            "Within moments, Sentrix captures both the raw frame and the annotated snapshot, "
            "pushes the live alert straight to the security dashboard, "
            "and dispatches instant notifications over Telegram and email."
        ),
        narration_hi=(
            "कुछ ही पलों में, सिस्टम असली और एनोटेटेड दोनों तस्वीरें सुरक्षित सेव करता है, "
            "लाइव डैशबोर्ड पर तुरंत अलर्ट भेजता है, "
            "और टेलीग्राम तथा ईमेल के ज़रिए सुरक्षा टीम को खबर कर देता है।"
        ),
        caption_hi_roman=(
            "Kuch hi seconds mein raw aur annotated snapshots save hote hain, "
            "live dashboard par alert aata hai, aur Telegram va email notification bhej diya jata hai."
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
        narration_en=(
            "Finally, the security operator reviews the evidence snapshot, "
            "acknowledges the alert with notes, and every step is saved in the searchable audit log, "
            "ready to export whenever a report is needed."
        ),
        narration_hi=(
            "आखिर में, सिक्योरिटी ऑपरेटर तस्वीर देखकर अलर्ट को एकनॉलेज करता है और नोट्स जोड़ता है। "
            "हर एक गतिविधि ऑडिट लॉग में दर्ज हो जाती है, जिसे कभी भी रिपोर्ट के लिए एक्सपोर्ट किया जा सकता है।"
        ),
        caption_hi_roman=(
            "Aakhir mein security operator snapshot dekhkar alert acknowledge karta hai. "
            "Har action audit log mein save hota hai aur CSV report ke roop mein export kiya ja sakta hai."
        ),
        bullets=[
            "PATCH /api/v1/events/{id} -> Status: ACKNOWLEDGED",
            "GET /api/v1/logs -> Full audit history recorded",
            "GET /api/v1/events/export.csv -> Compliance CSV exported",
        ],
        accent_bgr=(248, 189, 56),
    ),
]


async def _synthesize_edge_tts(
    text: str,
    out_mp3: Path,
    voice: str,
    rate: str = "-3%",
    pitch: str = "+0Hz",
) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, voice=voice, rate=rate, pitch=pitch)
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


def synthesize_audio_segment(
    text: str,
    out_wav: Path,
    ffmpeg_exe: str,
    *,
    voice: str,
    rate: str = "-3%",
) -> float:
    """Synthesize natural neural voice narration to normalized 44.1kHz mono WAV."""
    mp3_path = out_wav.with_suffix(".mp3")
    try:
        asyncio.run(_synthesize_edge_tts(text, mp3_path, voice=voice, rate=rate))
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


def _concat_wav_with_pause(
    wav_parts: list[Path],
    out_wav: Path,
    ffmpeg_exe: str,
    pause_seconds: float = 0.45,
) -> float:
    """Join WAV clips with a short natural pause between languages."""
    if len(wav_parts) == 1:
        shutil.copyfile(wav_parts[0], out_wav)
    else:
        silence_wav = out_wav.with_name(f"silence_{out_wav.name}")
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=mono",
                "-t",
                f"{pause_seconds:.2f}",
                str(silence_wav),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        list_file = out_wav.with_name(f"list_{out_wav.stem}.txt")
        entries: list[str] = []
        for idx, part in enumerate(wav_parts):
            entries.append(f"file '{part.as_posix()}'")
            if idx < len(wav_parts) - 1:
                entries.append(f"file '{silence_wav.as_posix()}'")
        list_file.write_text("\n".join(entries), encoding="utf-8")
        subprocess.run(
            [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out_wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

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
    caption_label: str,
    caption_text: str,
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
    cv2.rectangle(canvas, (32, 584), (WIDTH - 32, 696), (17, 24, 39), -1)
    cv2.rectangle(canvas, (32, 584), (WIDTH - 32, 696), (51, 65, 85), 1)
    cv2.putText(canvas, caption_label, (52, 608), cv2.FONT_HERSHEY_SIMPLEX, 0.48, scene.accent_bgr, 1, cv2.LINE_AA)
    _draw_wrapped_text(canvas, caption_text, (52, 636), WIDTH - 104, 0.54, (226, 232, 240), 1, 25)

    return canvas


def build_narrated_demo_video(
    output_path: Path | None = None,
    *,
    lang: str = "both",
) -> Path:
    """Generate an HD demo walkthrough video with natural English, Hindi, or bilingual voiceover."""
    import imageio_ffmpeg

    if lang not in ("en", "hi", "both"):
        raise ValueError("lang must be 'en', 'hi', or 'both'")

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    default_names = {
        "en": "sentrix_demo_narrated_en.mp4",
        "hi": "sentrix_demo_narrated_hi.mp4",
        "both": "sentrix_demo_narrated.mp4",
    }
    target_mp4 = output_path or (ROOT_DIR / "sample_videos" / default_names[lang])
    target_mp4.parent.mkdir(parents=True, exist_ok=True)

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
                en_dur = 0.0
                hi_dur = 0.0

                if lang == "en":
                    en_dur = synthesize_audio_segment(
                        scene.narration_en, seg_wav, ffmpeg_exe, voice=ENGLISH_VOICE, rate="-2%"
                    )
                    total_dur = en_dur
                elif lang == "hi":
                    hi_dur = synthesize_audio_segment(
                        scene.narration_hi, seg_wav, ffmpeg_exe, voice=HINDI_VOICE, rate="-3%"
                    )
                    total_dur = hi_dur
                else:
                    en_wav = tmp_dir / f"scene_{idx}_en.wav"
                    hi_wav = tmp_dir / f"scene_{idx}_hi.wav"
                    en_dur = synthesize_audio_segment(
                        scene.narration_en, en_wav, ffmpeg_exe, voice=ENGLISH_VOICE, rate="-2%"
                    )
                    hi_dur = synthesize_audio_segment(
                        scene.narration_hi, hi_wav, ffmpeg_exe, voice=HINDI_VOICE, rate="-3%"
                    )
                    total_dur = _concat_wav_with_pause([en_wav, hi_wav], seg_wav, ffmpeg_exe, pause_seconds=0.45)

                padded_s = total_dur + 0.55
                frame_count = max(15, int(round(padded_s * FPS)))
                en_frames = int(round((en_dur + 0.3) * FPS)) if lang == "both" else frame_count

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

                    if lang == "en":
                        c_label = "ENGLISH NARRATION"
                        c_text = scene.narration_en
                    elif lang == "hi":
                        c_label = "HINDI NARRATION (HINGLISH CAPTIONS)"
                        c_text = scene.caption_hi_roman
                    else:
                        if f_i < en_frames:
                            c_label = "ENGLISH + HINDI VOICEOVER  [EN]"
                            c_text = scene.narration_en
                        else:
                            c_label = "ENGLISH + HINDI VOICEOVER  [HI]"
                            c_text = scene.caption_hi_roman

                    writer.write(_render_scene_frame(scene, f_i, frame_count, preview, c_label, c_text))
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate natural English & Hindi narrated Sentrix AI demo videos.")
    parser.add_argument(
        "--lang",
        choices=["en", "hi", "both", "all"],
        default="all",
        help="Language variant to generate (default: all -> en, hi, and bilingual both)",
    )
    args = parser.parse_args(argv)

    targets = ["en", "hi", "both"] if args.lang == "all" else [args.lang]
    for target in targets:
        out = build_narrated_demo_video(lang=target)
        print(f"Generated [{target}]: {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
