from minio import Minio

from app.core.config import settings


def _build_minio_client() -> Minio:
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
    )


def ensure_bucket_exists(bucket_name: str | None = None) -> str:
    """Create the configured MinIO bucket if it does not already exist."""
    target_bucket = bucket_name or settings.MINIO_BUCKET
    client = _build_minio_client()

    if not client.bucket_exists(target_bucket):
        client.make_bucket(target_bucket)
        print(f"Created MinIO bucket: {target_bucket}")
    else:
        print(f"MinIO bucket already exists: {target_bucket}")

    return target_bucket


if __name__ == "__main__":
    ensure_bucket_exists()
