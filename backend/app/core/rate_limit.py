"""Atomic Redis fixed windows for expensive public and authenticated actions."""

import hashlib
import logging
from math import ceil

from fastapi import HTTPException
from redis import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

_FIXED_WINDOW = """
local count = redis.call('INCR', KEYS[1])
local ttl = redis.call('PTTL', KEYS[1])
if count == 1 or ttl < 0 then
    redis.call('PEXPIRE', KEYS[1], ARGV[1])
    ttl = tonumber(ARGV[1])
end
return {count, ttl}
"""


def rate_limit_key(bucket: str, identity: str) -> str:
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return f"riskdesk:ratelimit:{bucket}:{digest}"


def enforce_rate_limit(
    redis: Redis, key: str, limit: int, window_seconds: int, *, fail_closed: bool = False,
) -> None:
    if limit <= 0 or window_seconds <= 0:
        raise ValueError("Rate limit and window must be positive")
    try:
        count, ttl_ms = redis.eval(_FIXED_WINDOW, 1, key, window_seconds * 1000)
    except RedisError:
        # No exception text, key, identity or credential may enter this warning.
        logger.warning("rate_limit_redis_unavailable")
        if fail_closed:
            raise HTTPException(
                status_code=503, detail="Rate limit verification is temporarily unavailable",
            ) from None
        return
    if count > limit:
        raise HTTPException(
            status_code=429, detail="Too many requests",
            headers={"Retry-After": str(max(1, ceil(ttl_ms / 1000)))},
        )
