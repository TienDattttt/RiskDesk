"""Private Staging OTP regression. Never run against Production.

Run in the new Staging API image, on its private network, with its exact
Staging env file and mail-data mounted /mail:ro. Optional --https probes the
fixed Preview origin. No credentials, codes, tokens or response bodies print.
The only SQL writes create/deactivate this run's random synthetic fixtures.
Redis TTL changes and cleanup address exact keys bound to those fixtures.
"""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import argparse
import json
import re
import secrets
import sys
import time
import urllib.error
import urllib.request
from email import policy
from email.parser import Parser
from pathlib import Path
from urllib.parse import urlsplit

from redis import Redis
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.modules.auth.otp import PasswordOtpStore
from app.db.session import create_database_engine
from app.modules.users.models import User

PRIVATE_API = 'http://api:8000'
PREVIEW = 'https://riskdesk-eu5bmgi50-pth-aimy04s-projects.vercel.app'
DATABASE = 'riskdesk_pwa_stage_20261208'
AUTH = '/api/v1/auth/'


class StageOtpCheck:
    def __init__(self):
        self.settings = get_settings()
        assert self.settings.env == 'staging', 'Staging environment required'
        assert self.settings.smtp_host == 'smtp', 'Private capture SMTP required'
        assert not self.settings.smtp_use_tls and not self.settings.smtp_use_ssl, 'Private SMTP mode required'
        assert self.settings.app_public_url.rstrip('/') == PREVIEW, 'Unexpected Preview origin'
        parsed = urlsplit(self.settings.redis_url)
        assert parsed.hostname == 'redis' and 0 <= int(parsed.path.lstrip('/') or '0') <= 15, 'Unexpected private Redis'
        self.engine = create_database_engine(self.settings.database_url)
        self.assert_database()
        self.redis = Redis.from_url(self.settings.redis_url, decode_responses=True, socket_timeout=3)
        assert self.redis.ping(), 'Private Redis unavailable'
        self.store = PasswordOtpStore(self.redis, self.settings)
        self.run_id = secrets.token_hex(12)
        self.users = {}
        self.keys = set()
        self.checks = []
        self.last_request = 0
        self.otp_requests = 0
        self.verify_requests = 0
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def assert_database(self):
        with self.engine.connect() as connection:
            assert connection.scalar(text('SELECT DB_NAME()')) == DATABASE, 'Unexpected SQL database'

    def call(self, method, suffix, body=None, *, token=None, expected=200, base=PRIVATE_API):
        assert base in {PRIVATE_API, PREVIEW}, 'Unexpected request destination'
        if suffix in {'forgot-password', 'change-password/request-otp'}:
            self.otp_requests += 1
            assert self.otp_requests <= 25, 'OTP issue request budget exceeded'
        if suffix.endswith('verify-otp'):
            self.verify_requests += 1
            assert self.verify_requests <= 25, 'OTP verify request budget exceeded'
        time.sleep(max(0, 1.2 - (time.monotonic() - self.last_request)))
        self.last_request = time.monotonic()
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        request = urllib.request.Request(base + AUTH + suffix,
                 data=json.dumps(body).encode() if body is not None else None, headers=headers, method=method)
        try:
            response = self.opener.open(request, timeout=45)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            assert response.status == expected, 'Unexpected status for ' + suffix
            raw = response.read()
        return json.loads(raw) if raw else None

    def fixture(self, label, registration):
        address = 'pwa-otp-' + self.run_id + '-' + label + '@example.test'
        password = 'Stage-' + secrets.token_urlsafe(24)
        body = {'email': address, 'full_name': 'OTP Staging fixture ' + label, 'password': password}
        if registration:
            self.call('POST', 'register', body, expected=201)
        else:
            self.call('POST', 'register', body, expected=403)
            self.assert_database()
            with Session(self.engine) as session, session.begin():
                assert session.scalar(select(User.id).where(User.email == address)) is None, 'Fixture collision'
                session.add(User(email=address, full_name=body['full_name'], role='analyst', hashed_password=hash_password(password)))
        with Session(self.engine) as session:
            user = session.scalar(select(User).where(User.email == address))
            assert user is not None and user.role == 'analyst' and user.is_active, 'Fixture not created'
            fixture = {'email': address, 'password': password, 'id': user.id}
        self.users[label] = fixture
        return fixture

    def login(self, user):
        result = self.call('POST', 'login', {'email': user['email'], 'password': user['password']})
        assert set(result) == {'access_token', 'token_type', 'expires_in', 'user_info'}, 'Ordinary login unexpectedly changed'
        assert result['user_info']['id'] == user['id'], 'Login owner mismatch'
        return result['access_token']

    def mail_code(self, user, after, purpose):
        assert user['email'].startswith('pwa-otp-' + self.run_id + '-'), 'Foreign mail forbidden'
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            for path in sorted(Path('/mail').glob('*.json'), reverse=True):
                if path.name.startswith('.') or path.stat().st_mtime < after:
                    continue
                try:
                    record = json.loads(path.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    continue
                if user['email'] not in record.get('recipients', []):
                    continue
                message = Parser(policy=policy.default).parsestr(record['message'])
                if message.get('X-RiskDesk-Purpose') != purpose:
                    continue
                part = message.get_body(preferencelist=('plain',))
                content = part.get_content() if part else message.get_content()
                codes = re.findall(r'(?<![0-9])[0-9]{6}(?![0-9])', content)
                assert len(codes) == 1, 'Synthetic email code format invalid'
                return codes[0]
            time.sleep(.2)
        raise AssertionError('Synthetic verification mail not captured')

    def account_keys(self, user, purpose):
        assert user['email'].startswith('pwa-otp-' + self.run_id + '-'), 'Foreign Redis identity forbidden'
        account = self.store.account_key(user['email'], purpose)
        self.keys.update([account, account + ':cooldown', account + ':attempts'])
        return account

    def issue(self, user, *, token=None):
        purpose = 'change_password' if token else 'password_reset'
        self.account_keys(user, purpose)
        started = time.time()
        body = {'current_password': user['password']} if token else {'email': user['email']}
        result = self.call('POST', 'change-password/request-otp' if token else 'forgot-password', body, token=token)
        assert set(result) == {'message', 'challenge_id', 'expires_in', 'resend_after'}, 'Public credential leakage'
        key = self.store.challenge_key(result['challenge_id'])
        self.keys.add(key)
        data = json.loads(self.redis.get(key))
        assert data['user_id'] == user['id'] and data['purpose'] == purpose, 'Redis challenge owner mismatch'
        code = self.mail_code(user, started, 'password_change' if token else 'password_reset')
        return result['challenge_id'], code

    def expire_exact(self, user, key, *, purpose, challenge=None):
        self.assert_database()
        assert key in self.keys, 'Untracked Redis mutation forbidden'
        account = self.account_keys(user, purpose)
        if key not in {account, account + ':cooldown', account + ':attempts'}:
            raw = self.redis.get(key)
            assert raw is not None, 'Fixture Redis key absent'
            data = json.loads(raw)
            assert data['user_id'] == user['id'] and data['purpose'] == purpose, 'Redis owner mismatch'
            if challenge:
                assert data['challenge'] == challenge, 'Redis challenge mismatch'
        assert self.redis.expire(key, 1), 'Fixture TTL update failed'
        time.sleep(1.2)

    def verify(self, challenge, code, *, token=None, expected=200):
        result = self.call('POST', 'change-password/verify-otp' if token else 'password-reset/verify-otp',
                           {'challenge_id': challenge, 'otp': code}, token=token, expected=expected)
        if expected == 200:
            assert result['expires_in'] == 300 and len(result['verification_token']) >= 32, 'Invalid grant contract'
            self.keys.add(self.store.grant_key(result['verification_token']))
            return result['verification_token']

    def run(self, https=False):
        registration = self.call('GET', 'register')['enabled']
        if https:
            assert self.call('GET', 'register', base=PREVIEW)['enabled'] == registration, 'HTTPS proxy mismatch'
            self.checks.append('fixed_preview_https_proxy')
        a, b, c = [self.fixture(label, registration) for label in ('a', 'b', 'c')]
        a_token, a_other, b_token = self.login(a), self.login(a), self.login(b)
        self.checks.append('ordinary_login_without_otp')

        unknown = {'email': 'pwa-otp-' + self.run_id + '-missing@example.test'}
        self.account_keys(unknown, 'password_reset')
        missing = self.call('POST', 'forgot-password', {'email': unknown['email']})
        self.keys.add(self.store.challenge_key(missing['challenge_id']))
        challenge, code = self.issue(a)
        repeated = self.call('POST', 'forgot-password', {'email': a['email']})
        assert set(missing) == set(repeated) and missing['message'] == repeated['message'], 'Unknown email disclosure'
        assert repeated['challenge_id'] == challenge and 0 < repeated['resend_after'] < 60, 'Cooldown not shared'
        self.verify(challenge, code, token=a_token, expected=400)
        grant = self.verify(challenge, code)
        self.verify(challenge, code, expected=400)
        reset = {'verification_token': grant, 'new_password': 'Stage-' + secrets.token_urlsafe(24)}
        self.call('POST', 'reset-password', reset, expected=204)
        self.call('POST', 'reset-password', reset, expected=400)
        for token in (a_token, a_other):
            self.call('GET', 'me', token=token, expected=401)
        a['password'] = reset['new_password']
        a_token, a_other = self.login(a), self.login(a)
        self.checks.append('forgot_uniform_cooldown_replay_and_session_revocation')

        self.call('POST', 'change-password/request-otp', {'current_password': 'incorrect-fixture-password'}, token=a_token, expected=400)
        challenge, code = self.issue(a, token=a_token)
        self.verify(challenge, code, expected=400)
        self.verify(challenge, code, token=a_other, expected=400)
        self.verify(challenge, code, token=b_token, expected=400)
        grant = self.verify(challenge, code, token=a_token)
        body = {'verification_token': grant, 'new_password': 'Stage-' + secrets.token_urlsafe(24)}
        self.call('POST', 'change-password', body, token=a_other, expected=400)
        self.call('POST', 'change-password', body, token=a_token, expected=204)
        for token in (a_token, a_other):
            self.call('GET', 'me', token=token, expected=401)
        a['password'] = body['new_password']
        self.login(a)
        self.checks.append('change_current_password_email_session_owner_and_purpose_binding')

        challenge, code = self.issue(c)
        wrong = '000000' if code != '000000' else '111111'
        for _ in range(5):
            self.verify(challenge, wrong, expected=400)
        self.verify(challenge, code, expected=400)
        account = self.account_keys(c, 'password_reset')
        locked = self.call('POST', 'forgot-password', {'email': c['email']})
        assert locked['resend_after'] > 600 and locked['challenge_id'] == challenge, 'Attempt lock bypassed'
        self.expire_exact(c, account + ':attempts', purpose='password_reset')
        self.expire_exact(c, account + ':cooldown', purpose='password_reset')
        replacement, new_code = self.issue(c)
        self.verify(challenge, code, expected=400)
        self.expire_exact(c, self.store.challenge_key(replacement), purpose='password_reset', challenge=replacement)
        self.verify(replacement, new_code, expected=400)
        self.expire_exact(c, account + ':cooldown', purpose='password_reset')
        challenge, code = self.issue(c)
        grant = self.verify(challenge, code)
        self.expire_exact(c, self.store.grant_key(grant), purpose='password_reset', challenge=challenge)
        self.call('POST', 'reset-password', {'verification_token': grant, 'new_password': 'Stage-' + secrets.token_urlsafe(24)}, expected=400)
        self.call('POST', 'reset-password', {'token': 'retired-link-payload', 'new_password': 'Stage-' + secrets.token_urlsafe(24)}, expected=422)
        self.checks.append('five_attempt_lock_resend_invalidates_old_code_challenge_and_grant_expiry')

    def cleanup(self):
        self.assert_database()
        with self.engine.begin() as connection:
            for user in self.users.values():
                assert user['email'].startswith('pwa-otp-' + self.run_id + '-'), 'Foreign SQL cleanup forbidden'
                result = connection.execute(text('UPDATE users SET is_active=0, auth_version=auth_version+1 WHERE id=:id AND email=:email'), {'id': user['id'], 'email': user['email']})
                assert result.rowcount == 1, 'Fixture cleanup mismatch'
        if self.keys:
            self.redis.delete(*self.keys)
        self.redis.close()
        self.engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--https', action='store_true', help='Also probe the fixed Preview HTTPS auth proxy')
    args = parser.parse_args()
    test = None
    failure = None
    try:
        test = StageOtpCheck()
        test.run(https=args.https)
    except Exception as exc:
        failure = type(exc).__name__
    finally:
        if test is not None:
            try:
                test.cleanup()
            except Exception as exc:
                failure = failure or 'Cleanup' + type(exc).__name__
        print(json.dumps({'status': 'failed' if failure else 'passed', 'failure': failure,
                          'checks': test.checks if test else [], 'fixture_users': len(test.users) if test else 0,
                          'otp_issue_requests': test.otp_requests if test else 0,
                          'otp_verify_requests': test.verify_requests if test else 0,
                          'external_email_sent': False}))
    return 1 if failure else 0


if __name__ == '__main__':
    sys.exit(main())
