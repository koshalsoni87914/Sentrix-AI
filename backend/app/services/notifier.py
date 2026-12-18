import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from email.message import EmailMessage
import logging
from typing import Any

import aiosmtplib
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.metrics import ALERT_DELIVERIES_TOTAL
from app.models.enums import NotificationChannel, Severity
from app.models.notification_setting import NotificationSetting
from app.services.activity import log_activity

logger = logging.getLogger(__name__)

_SEVERITY_RANK: dict[Severity, int] = {
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
}


@dataclass(frozen=True)
class AlertPayload:
    """Alert details passed to notification channels."""

    event_id: str
    camera_id: str
    camera_name: str
    zone_id: str | None
    zone_name: str
    track_id: int
    confidence: float
    severity: Severity
    detected_at: str
    snapshot_key: str | None = None
    annotated_key: str | None = None
    snapshot_url: str | None = None
    annotated_jpeg: bytes | None = None


def severity_meets_minimum(event_severity: Severity, min_severity: Severity) -> bool:
    """Return True if event_severity >= min_severity."""
    return _SEVERITY_RANK[event_severity] >= _SEVERITY_RANK[min_severity]


class NotifierService:
    """Delivers intrusion alerts via Telegram and SMTP email with retry/backoff."""

    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 1.0,
        smtp_sender: Callable[..., Awaitable[Any]] | None = None,
    ) -> None:
        self.max_retries = max_retries
        self.base_delay = base_delay
        self._smtp_sender = smtp_sender or aiosmtplib.send

    @staticmethod
    def format_message(alert: AlertPayload) -> str:
        return (
            f"INTRUSION ALERT [{alert.severity.value.upper()}]\n"
            f"Camera: {alert.camera_name}\n"
            f"Zone: {alert.zone_name}\n"
            f"Track ID: {alert.track_id} (conf {alert.confidence:.2f})\n"
            f"Time: {alert.detected_at}"
        )

    async def send_telegram(self, chat_id: str, alert: AlertPayload) -> None:
        """Send an alert photo (or text fallback) via the Telegram Bot API."""
        token = settings.TELEGRAM_BOT_TOKEN.strip()
        if not token or token.startswith("your-"):
            raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")

        caption = self.format_message(alert)
        base_url = f"https://api.telegram.org/bot{token}"

        async with httpx.AsyncClient(timeout=15.0) as client:
            if alert.annotated_jpeg:
                response = await client.post(
                    f"{base_url}/sendPhoto",
                    data={"chat_id": chat_id, "caption": caption},
                    files={"photo": ("intrusion.jpg", alert.annotated_jpeg, "image/jpeg")},
                )
            else:
                response = await client.post(
                    f"{base_url}/sendMessage",
                    json={"chat_id": chat_id, "text": caption},
                )
            response.raise_for_status()

    async def send_email(self, recipient: str, alert: AlertPayload) -> None:
        """Send an intrusion alert email via SMTP with the annotated snapshot attached."""
        if not settings.SMTP_HOST or settings.SMTP_HOST == "smtp.example.com":
            raise RuntimeError("SMTP_HOST is not configured")

        msg = EmailMessage()
        msg["Subject"] = f"[Sentrix AI] {alert.severity.value.upper()} Intrusion - {alert.camera_name} / {alert.zone_name}"
        msg["From"] = settings.SMTP_USER or "alerts@sentrix.ai"
        msg["To"] = recipient
        msg.set_content(self.format_message(alert))

        if alert.annotated_jpeg:
            msg.add_attachment(
                alert.annotated_jpeg,
                maintype="image",
                subtype="jpeg",
                filename=f"intrusion_{alert.event_id}.jpg",
            )

        await self._smtp_sender(
            msg,
            hostname=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USER or None,
            password=settings.SMTP_PASSWORD or None,
            start_tls=True,
        )

    async def _send_with_retry(
        self,
        channel: NotificationChannel,
        target: str,
        alert: AlertPayload,
    ) -> tuple[bool, str | None]:
        """Attempt delivery with exponential backoff; never raises."""
        delay = self.base_delay
        last_error: str | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                if channel == NotificationChannel.TELEGRAM:
                    await self.send_telegram(target, alert)
                elif channel == NotificationChannel.EMAIL:
                    await self.send_email(target, alert)
                logger.info(
                    "Notification sent via %s to %s for event %s",
                    channel.value,
                    target,
                    alert.event_id,
                )
                return True, None
            except Exception as exc:
                last_error = str(exc)
                logger.warning(
                    "Notification attempt %d/%d failed (%s -> %s): %s",
                    attempt,
                    self.max_retries,
                    channel.value,
                    target,
                    exc,
                )
                if attempt < self.max_retries and delay > 0:
                    await asyncio.sleep(delay)
                    delay *= 2.0

        return False, last_error

    async def notify_for_event(self, db: Session, alert: AlertPayload) -> list[dict[str, Any]]:
        """Dispatch notifications for all matching enabled NotificationSetting records."""
        settings_rows = list(
            db.scalars(select(NotificationSetting).where(NotificationSetting.is_enabled.is_(True)))
        )
        results: list[dict[str, Any]] = []

        for cfg in settings_rows:
            if not severity_meets_minimum(alert.severity, cfg.min_severity):
                continue

            ok, error = await self._send_with_retry(cfg.channel, cfg.target, alert)
            status_label = "sent" if ok else "failed"
            ALERT_DELIVERIES_TOTAL.labels(
                channel=cfg.channel.value,
                status="success" if ok else "failure",
            ).inc()
            log_activity(
                db,
                action_type=f"notification.{status_label}",
                message=f"Notification {status_label} via {cfg.channel.value} to {cfg.target} for event {alert.event_id}",
                meta={
                    "event_id": alert.event_id,
                    "channel": cfg.channel.value,
                    "target": cfg.target,
                    "success": ok,
                    "error": error,
                },
            )
            results.append(
                {
                    "channel": cfg.channel.value,
                    "target": cfg.target,
                    "success": ok,
                    "error": error,
                }
            )

        if results:
            db.commit()
        return results


notifier_service = NotifierService()
