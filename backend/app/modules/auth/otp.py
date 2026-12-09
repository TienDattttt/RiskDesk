"""Password OTP state. All transitions are atomic in Redis; secrets never enter logs."""
import hashlib
import hmac
import json
import secrets

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.core.config import Settings

_ISSUE = """
local latest = redis.call('GET', KEYS[2])
local cooldown = redis.call('TTL', KEYS[3])
local attempts = tonumber(redis.call('GET', KEYS[4]) or '0')
if attempts >= 5 then cooldown = math.max(cooldown, redis.call('TTL', KEYS[4])) end
if latest and (attempts >= 5 or cooldown > 0) then
    return {latest, 0, math.max(0, redis.call('TTL', KEYS[2])), math.max(0, cooldown)}
end
if attempts >= 5 then
    redis.call('SET', KEYS[1], ARGV[2], 'EX', 300)
    redis.call('SET', KEYS[2], ARGV[1], 'EX', 300)
    return {ARGV[1], 0, 300, math.max(0, redis.call('TTL', KEYS[4]))}
end
if cooldown > 0 then
    redis.call('SET', KEYS[1], ARGV[2], 'EX', 300)
    redis.call('SET', KEYS[2], ARGV[1], 'EX', 300)
    return {ARGV[1], 0, 300, cooldown}
end
redis.call('SET', KEYS[1], ARGV[2], 'EX', 300)
redis.call('SET', KEYS[2], ARGV[1], 'EX', 300)
redis.call('SET', KEYS[3], '1', 'EX', 60)
return {ARGV[1], 1, 300, 60}
"""
_VERIFY = """
local raw = redis.call('GET', KEYS[1])
if not raw then return 0 end
local data = cjson.decode(raw)
if data.purpose ~= ARGV[2] or data.binding ~= ARGV[3] then return 0 end
if redis.call('GET', KEYS[2]) ~= ARGV[1] then return 0 end
if tonumber(redis.call('GET', KEYS[3]) or '0') >= 5 then return 0 end
if data.digest ~= ARGV[4] or data.user_id == 0 then
    local count = redis.call('INCR', KEYS[3])
    if count == 1 then redis.call('EXPIRE', KEYS[3], 900) end
    return 0
end
redis.call('DEL', KEYS[1])
redis.call('SET', KEYS[4], ARGV[5], 'EX', 300)
redis.call('EXPIRE', KEYS[2], 300)
return 1
"""
_CONSUME = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
if redis.call('GET', KEYS[2]) ~= ARGV[2] then return 0 end
redis.call('DEL', KEYS[1], KEYS[2])
return 1
"""
_INVALIDATE = """
local raw = redis.call('GET', KEYS[1])
if raw then
    local data = cjson.decode(raw)
    data.digest = ''
    data.user_id = 0
    local ttl = redis.call('PTTL', KEYS[1])
    if ttl > 0 then redis.call('SET', KEYS[1], cjson.encode(data), 'PX', ttl) end
end
return 1
"""


def invalid_otp():
    return HTTPException(status_code=400, detail='Invalid or expired verification')


class PasswordOtpStore:
    def __init__(self, redis, settings: Settings):
        self.redis = redis
        self.secret = settings.jwt_secret.get_secret_value().encode()

    def digest(self, purpose, value):
        return hmac.new(self.secret, (purpose + '\0' + value).encode(), hashlib.sha256).hexdigest()

    def account_key(self, email, purpose):
        return 'riskdesk:password-otp:account:' + self.digest('account', purpose + '\0' + email.strip().casefold())

    def challenge_key(self, challenge):
        return 'riskdesk:password-otp:challenge:' + self.digest('challenge', challenge)

    def grant_key(self, grant):
        return 'riskdesk:password-otp:grant:' + self.digest('grant', grant)

    def _call(self, method, *args):
        try:
            return getattr(self.redis, method)(*args)
        except RedisError:
            raise HTTPException(status_code=503, detail='Password verification is temporarily unavailable') from None

    def issue(self, *, email, user_id, auth_version, purpose, binding='', include_ttl=False):
        challenge = secrets.token_urlsafe(32)
        otp = f'{secrets.randbelow(1_000_000):06d}'
        account = self.account_key(email, purpose)
        data = dict(account=account, challenge=challenge, user_id=user_id or 0,
                    auth_version=auth_version, purpose=purpose, binding=binding,
                    digest=self.digest('otp', challenge + '\0' + otp))
        result, issued, expires_in, resend_after = self._call('eval', _ISSUE, 4, self.challenge_key(challenge), account,
                                    account + ':cooldown', account + ':attempts', challenge, json.dumps(data))
        pair = (result, otp if issued == 1 else None)
        return (*pair, expires_in, resend_after) if include_ttl else pair

    def invalidate(self, challenge):
        # Preserve opaque public metadata/cooldown for anti-enumeration even
        # when mail fails; replace the credential with an unusable decoy.
        self._call('eval', _INVALIDATE, 1, self.challenge_key(challenge))

    def verify(self, challenge, otp, *, purpose, binding):
        raw = self._call('get', self.challenge_key(challenge))
        if not raw:
            raise invalid_otp()
        data = json.loads(raw)
        grant = secrets.token_urlsafe(48)
        # The grant contains no OTP digest. Only its keyed hash is used as Redis key.
        data.pop('digest', None)
        result = self._call('eval', _VERIFY, 4, self.challenge_key(challenge), data['account'],
                            data['account'] + ':attempts', self.grant_key(grant), challenge, purpose, binding,
                            self.digest('otp', challenge + '\0' + otp), json.dumps(data))
        if result != 1:
            raise invalid_otp()
        return grant

    def peek_grant(self, grant, *, purpose, binding):
        raw = self._call('get', self.grant_key(grant))
        if not raw:
            raise invalid_otp()
        data = json.loads(raw)
        if data['purpose'] != purpose or data['binding'] != binding:
            raise invalid_otp()
        if self._call('get', data['account']) != data['challenge']:
            raise invalid_otp()
        return data

    def consume_grant(self, grant, data):
        result = self._call('eval', _CONSUME, 2, self.grant_key(grant), data['account'],
                            json.dumps(data), data['challenge'])
        if result != 1:
            raise invalid_otp()
