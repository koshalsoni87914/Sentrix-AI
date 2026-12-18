import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _get_fernet() -> Fernet:
    """Return a Fernet instance configured from FERNET_KEY (or derived from JWT_SECRET if unset)."""
    key_value = settings.FERNET_KEY.strip()
    if key_value and not key_value.startswith("change-this-"):
        try:
            return Fernet(key_value.encode("utf-8"))
        except (ValueError, TypeError):
            pass
    digest = hashlib.sha256(settings.JWT_SECRET.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_rtsp_url(plain_url: str) -> str:
    """Encrypt a camera stream URL/path for storage at rest."""
    return _get_fernet().encrypt(plain_url.encode("utf-8")).decode("utf-8")


def decrypt_rtsp_url(stored_value: str) -> str:
    """Decrypt a stored camera stream URL, falling back to plaintext if unencrypted."""
    try:
        return _get_fernet().decrypt(stored_value.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return stored_value
