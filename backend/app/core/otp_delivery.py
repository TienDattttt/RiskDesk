"""Durable OTP delivery budgets, shared by reset/change and all API workers.

Limits match the accepted Staging member gateway. Redis AOF is required by the
release preflight. A reservation precedes SMTP and is never refunded on failure.
"""
import hashlib
import hmac
import time

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import Settings

_RESERVE = """
for i = 1, 4 do
    if tonumber(redis.call('GET', KEYS[i]) or '0') >= tonumber(ARGV[i]) then return 0 end
end
for i = 1, 4 do
    local value = redis.call('INCR', KEYS[i])
    if value == 1 then redis.call('EXPIRE', KEYS[i], tonumber(ARGV[i + 4])) end
end
return 1
"""


def reserve_otp_delivery(settings: Settings, recipient: str, *, redis=None, now=None) -> bool:
    """No plaintext email/OTP in keys; unavailable storage fails closed."""
    timestamp = int(time.time() if now is None else now)
    sender = (settings.smtp_from_email or settings.smtp_username or '').strip().casefold()
    secret = settings.jwt_secret.get_secret_value().encode()
    def digest(value):
        return hmac.new(secret, value.encode(), hashlib.sha256).hexdigest()
    prefix = 'riskdesk:otp-mail:' + settings.env + ':' + digest(sender) + ':'
    account = digest(recipient.strip().casefold())
    hour, day = timestamp // 3600, timestamp // 86400
    keys = [prefix + f'global:hour:{hour}', prefix + f'global:day:{day}',
            prefix + f'{account}:hour:{hour}', prefix + f'{account}:day:{day}']
    # Keep completed-window keys briefly for diagnostics; expiry never resets.
    ttls = [3600 - timestamp % 3600 + 60, 86400 - timestamp % 86400 + 60] * 2
    owned = redis is None
    client = redis if redis is not None else Redis.from_url(
        settings.redis_url, socket_connect_timeout=2, socket_timeout=2)
    try:
        return client.eval(_RESERVE, 4, *keys, 40, 200, 5, 10, *ttls) == 1
    except (RedisError, OSError, ValueError):
        return False
    finally:
        if owned:
            client.close()
