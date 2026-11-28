import base64
import hashlib
import hmac
import math
import os
import threading
import time
from collections import deque

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import Request

from app.config import settings

ENC_PREFIX = "enc:v1:"
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _derive_key(purpose: bytes) -> bytes:
    """Derive a 32-byte key via HKDF-SHA256 from DATA_ENCRYPTION_KEY (or fallback in dev)."""
    raw_secret = (settings.data_encryption_key or settings.secret_key).encode("utf-8")
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"natal-missionario-v1",
        info=purpose,
    )
    return hkdf.derive(raw_secret)


def _get_enc_key() -> bytes:
    return _derive_key(b"pii-aes-256-gcm")


def _get_hmac_key() -> bytes:
    return _derive_key(b"cpf-blind-index-hmac")


def encrypt_pii(value: str | None) -> str | None:
    """Encrypt sensitive PII using AES-256-GCM with a random 12-byte nonce."""
    if value is None:
        return None
    if value == "":
        return ""
    nonce = os.urandom(12)
    aesgcm = AESGCM(_get_enc_key())
    ciphertext = aesgcm.encrypt(nonce, value.encode("utf-8"), None)
    token = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{ENC_PREFIX}{token}"


def decrypt_pii(value: str | None) -> str | None:
    """Decrypt AES-256-GCM encrypted PII; returns plaintext unchanged for legacy values."""
    if value is None:
        return None
    if not value.startswith(ENC_PREFIX):
        return value
    raw = base64.urlsafe_b64decode(value[len(ENC_PREFIX) :].encode("ascii"))
    nonce, ciphertext = raw[:12], raw[12:]
    aesgcm = AESGCM(_get_enc_key())
    return aesgcm.decrypt(nonce, ciphertext, None).decode("utf-8")


def compute_cpf_hash(cpf_digits: str) -> str:
    """Compute a deterministic HMAC-SHA256 blind index for CPF uniqueness and lookup."""
    return hmac.new(_get_hmac_key(), cpf_digits.encode("utf-8"), hashlib.sha256).hexdigest()


def mask_cpf(cpf_digits: str) -> str:
    """Mask CPF for UI display according to LGPD data-minimization (XXX.***.***-XX)."""
    if len(cpf_digits) != 11:
        return "***.***.***-**"
    return f"{cpf_digits[:3]}.***.***-{cpf_digits[9:]}"


def sanitize_csv_cell(value: str) -> str:
    """Neutralize spreadsheet formula injection characters in CSV exports."""
    if value and value.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def get_client_ip(request: Request) -> str:
    """Extract client IP respecting Cloud Run X-Forwarded-For header."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_cleanup = time.monotonic()

    def check_limit(self, key: str, max_requests: int, window_seconds: int) -> int | None:
        """Record a hit or return retry_after seconds if the rate limit is exceeded."""
        now = time.monotonic()
        cutoff = now - window_seconds

        with self._lock:
            if now - self._last_cleanup > 300:
                stale_keys = [
                    k for k, q in self._buckets.items() if not q or q[-1] < now - 3600
                ]
                for k in stale_keys:
                    del self._buckets[k]
                self._last_cleanup = now

            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= max_requests:
                retry_after = max(1, math.ceil(bucket[0] + window_seconds - now))
                return retry_after

            bucket.append(now)
            return None

    def clear(self) -> None:
        """Reset all tracked buckets (used in tests)."""
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()
