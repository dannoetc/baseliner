import hashlib
import hmac


def derive_bulk_enroll_token(token_id: str, bulk_secret: str, device_key: str) -> str:
    signature = hmac.new(
        bulk_secret.encode("utf-8"), device_key.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return f"{token_id}.{signature}"
