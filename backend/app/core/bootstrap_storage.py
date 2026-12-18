from app.core.config import settings
from app.services.storage import build_minio_client


def ensure_bucket_exists(bucket_name: str | None = None) -> str:
    """Create the configured MinIO bucket if it does not already exist."""
    target_bucket = bucket_name or settings.MINIO_BUCKET
    client = build_minio_client()

    if not client.bucket_exists(target_bucket):
        client.make_bucket(target_bucket)
        print(f"Created MinIO bucket: {target_bucket}")
    else:
        print(f"MinIO bucket already exists: {target_bucket}")

    return target_bucket


if __name__ == "__main__":
    ensure_bucket_exists()
