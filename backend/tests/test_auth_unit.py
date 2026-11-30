import pytest
from fastapi import HTTPException

from app.auth import DEVICE_KEY_PREFIX, _RateLimiter, generate_device_key, hash_device_key


def test_device_key_format_and_hash():
    key = generate_device_key()
    assert key.startswith(DEVICE_KEY_PREFIX)
    assert len(key) > 40
    assert hash_device_key(key) == hash_device_key(key)
    assert len(hash_device_key(key)) == 64
    assert generate_device_key() != key


def test_rate_limiter_blocks_after_limit():
    limiter = _RateLimiter()
    for _ in range(3):
        limiter.check("device", 3)
    with pytest.raises(HTTPException) as exc:
        limiter.check("device", 3)
    assert exc.value.status_code == 429
    limiter.check("other-device", 3)  # otro visor no se ve afectado


def test_rate_limiter_disabled_with_zero():
    limiter = _RateLimiter()
    for _ in range(1000):
        limiter.check("device", 0)
