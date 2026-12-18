from datetime import timedelta
import io
from uuid import UUID

import cv2
from minio import Minio
import numpy as np

from app.core.config import settings


def build_minio_client() -> Minio:
    """Create a MinIO client from application settings."""
    endpoint = settings.MINIO_ENDPOINT.strip()
    secure = False

    if endpoint.startswith("https://"):
        secure = True
        endpoint = endpoint.removeprefix("https://")
    elif endpoint.startswith("http://"):
        endpoint = endpoint.removeprefix("http://")

    return Minio(
        endpoint=endpoint,
        access_key=settings.MINIO_ACCESS_KEY,
        secret_key=settings.MINIO_SECRET_KEY,
        secure=secure,
        region="us-east-1",
    )


def encode_jpeg(frame: np.ndarray, quality: int = 90) -> bytes:
    """Encode an OpenCV BGR frame into JPEG bytes."""
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise ValueError("Failed to encode frame to JPEG")
    return buf.tobytes()


class StorageService:
    """S3-compatible MinIO storage wrapper for raw and annotated intrusion snapshots."""

    def __init__(self, client: Minio | None = None, bucket: str | None = None) -> None:
        self._client = client
        self.bucket = bucket or settings.MINIO_BUCKET

    @property
    def client(self) -> Minio:
        if self._client is None:
            self._client = build_minio_client()
        return self._client

    def ensure_bucket(self) -> None:
        """Create the configured MinIO bucket if it does not exist."""
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)

    def upload_bytes(
        self,
        object_key: str,
        data: bytes,
        content_type: str = "image/jpeg",
    ) -> str:
        """Upload raw bytes to MinIO and return the object key."""
        self.ensure_bucket()
        stream = io.BytesIO(data)
        self.client.put_object(
            bucket_name=self.bucket,
            object_name=object_key,
            data=stream,
            length=len(data),
            content_type=content_type,
        )
        return object_key

    def upload_snapshots(
        self,
        *,
        camera_id: UUID | str,
        event_id: UUID | str,
        raw_frame: np.ndarray,
        annotated_frame: np.ndarray,
    ) -> tuple[str, str]:
        """Encode and upload raw and annotated JPEG snapshots, returning their object keys."""
        raw_key = f"events/{camera_id}/{event_id}/raw.jpg"
        annotated_key = f"events/{camera_id}/{event_id}/annotated.jpg"
        self.upload_bytes(raw_key, encode_jpeg(raw_frame))
        self.upload_bytes(annotated_key, encode_jpeg(annotated_frame))
        return raw_key, annotated_key

    def get_presigned_url(self, object_key: str, expires_seconds: int = 3600) -> str:
        """Generate a presigned GET URL for a stored snapshot object key."""
        return self.client.presigned_get_object(
            bucket_name=self.bucket,
            object_name=object_key,
            expires=timedelta(seconds=expires_seconds),
        )

    def delete_object(self, object_key: str) -> None:
        """Delete a single object from MinIO if present."""
        self.client.remove_object(bucket_name=self.bucket, object_name=object_key)


storage_service = StorageService()
