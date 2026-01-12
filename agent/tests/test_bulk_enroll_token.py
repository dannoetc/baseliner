import hashlib
import hmac
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent.enroll_utils import derive_bulk_enroll_token  # noqa: E402


def test_derive_bulk_enroll_token() -> None:
    token_id = "tok-123"
    bulk_secret = "secret-456"
    device_key = "device-789"
    signature = hmac.new(
        bulk_secret.encode("utf-8"), device_key.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    assert derive_bulk_enroll_token(token_id, bulk_secret, device_key) == f"{token_id}.{signature}"
