"""Supervised real Gmail OTP UAT for one explicitly approved Staging recipient.

The operator must arm and finally disable the separate SMTP gateway. This
script never arms it, reads sender secrets, retries a POST, or sends a resend.
Run only after deployment with exact Staging env and mail-data mounted /mail:ro.
Capture proves API/mail composition; the operator separately verifies gateway
transport success. Exactly two OTP issue calls are permitted in this process.
"""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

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
from app.core.security import verify_password
from app.db.session import create_database_engine
from app.modules.auth.otp import PasswordOtpStore
from app.modules.users.models import User

RECIPIENT = 'yiyuyg123a@gmail.com'
BASE = 'http://api:8000/api/v1/auth/'
DATABASE = 'riskdesk_pwa_stage_20261208'
PREVIEW = 'https://riskdesk-eu5bmgi50-pth-aimy04s-projects.vercel.app'


class Blocked(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


class GmailOtpUat:
    def __init__(self):
        self.settings = get_settings()
        assert self.settings.env == 'staging', 'Staging required'
        assert self.settings.smtp_host == 'smtp' and self.settings.smtp_port == 1025, 'Private gateway required'
        assert not self.settings.smtp_use_tls and not self.settings.smtp_use_ssl, 'Private SMTP required'
        assert self.settings.app_public_url.rstrip('/') == PREVIEW, 'Unexpected Preview origin'
        parsed = urlsplit(self.settings.redis_url)
        assert parsed.hostname == 'redis' and 0 <= int(parsed.path.lstrip('/') or '0') <= 15, 'Unexpected Redis'
        self.engine = create_database_engine(self.settings.database_url)
        self.assert_database()
        self.redis = Redis.from_url(self.settings.redis_url, decode_responses=True, socket_timeout=3)
        assert self.redis.ping(), 'Private Redis unavailable'
        self.store = PasswordOtpStore(self.redis, self.settings)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.original_password = 'Stage-' + secrets.token_urlsafe(28)
        self.password = self.original_password
        self.created_id = None
        self.registration_attempted = False
        self.issue_calls = 0
        self.keys = set()
        self.statuses = []
        self.step = 'preflight'
        self.last_request = 0
        self.cleaned = False

    def assert_database(self):
        with self.engine.connect() as connection:
            assert connection.scalar(text('SELECT DB_NAME()')) == DATABASE, 'Unexpected SQL database'

    def assert_absent(self):
        self.assert_database()
        with Session(self.engine) as session:
            if session.scalar(select(User.id).where(User.email == RECIPIENT)) is not None:
                raise Blocked('ApprovedRecipientAlreadyExists')

    def request(self, method, path, body=None, token=None, expected=200):
        if path in {'forgot-password', 'change-password/request-otp'}:
            self.issue_calls += 1
            assert self.issue_calls <= 2, 'Two-email request budget exceeded'
        time.sleep(max(0, 1.2 - (time.monotonic() - self.last_request)))
        self.last_request = time.monotonic()
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        request = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                         headers=headers, method=method)
        # Deliberately one transport attempt. No POST retry, redirect or resend.
        try:
            response = self.opener.open(request, timeout=45)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            self.statuses.append({'step': self.step, 'route': path, 'status': response.status})
            assert response.status == expected, 'Unexpected response status'
            raw = response.read()
        return json.loads(raw) if raw else None

    def track_account(self, purpose):
        assert self.created_id is not None, 'Owned account required'
        account = self.store.account_key(RECIPIENT, purpose)
        self.keys.update({account, account + ':cooldown', account + ':attempts'})

    def issue(self, *, token=None):
        purpose = 'change_password' if token else 'password_reset'
        self.track_account(purpose)
        after = time.time()
        body = {'current_password': self.password} if token else {'email': RECIPIENT}
        result = self.request('POST', 'change-password/request-otp' if token else 'forgot-password', body, token)
        assert set(result) == {'message', 'challenge_id', 'expires_in', 'resend_after'}, 'Credential disclosure'
        key = self.store.challenge_key(result['challenge_id'])
        raw = self.redis.get(key)
        assert raw is not None, 'Challenge missing'
        metadata = json.loads(raw)
        assert metadata['user_id'] == self.created_id and metadata['purpose'] == purpose, 'Challenge owner mismatch'
        self.keys.add(key)
        code = self.capture(after, 'password_change' if token else 'password_reset')
        return result['challenge_id'], code

    def capture(self, after, purpose):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            for path in sorted(Path('/mail').glob('*.json'), reverse=True):
                if path.name.startswith('.') or path.stat().st_mtime < after:
                    continue
                try:
                    record = json.loads(path.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    continue
                # Only this approved recipient's new messages may be consumed.
                if record.get('recipients') != [RECIPIENT]:
                    continue
                message = Parser(policy=policy.default).parsestr(record['message'])
                if message.get('X-RiskDesk-Purpose') != purpose:
                    continue
                body = message.get_body(preferencelist=('plain',))
                content = body.get_content() if body else message.get_content()
                codes = re.findall(r'(?<![0-9])[0-9]{6}(?![0-9])', content)
                assert len(codes) == 1, 'Unexpected code format'
                return codes[0]
            time.sleep(.2)
        raise AssertionError('Approved verification capture missing')

    def login(self):
        result = self.request('POST', 'login', {'email': RECIPIENT, 'password': self.password})
        assert set(result) == {'access_token', 'token_type', 'expires_in', 'user_info'}, 'Unexpected login contract'
        assert result['user_info']['id'] == self.created_id, 'Login owner mismatch'
        return result['access_token']

    def run(self):
        self.assert_absent()
        if not self.request('GET', 'register')['enabled']:
            raise Blocked('RegistrationDisabled')
        self.assert_absent()
        self.step = 'create_approved_fixture'
        self.registration_attempted = True
        registered = self.request('POST', 'register', {'email': RECIPIENT, 'full_name': 'RiskDesk email UAT', 'password': self.password}, expected=201)
        assert registered['user_info']['email'] == RECIPIENT, 'Registration owner mismatch'
        self.created_id = registered['user_info']['id']
        with Session(self.engine) as session:
            owner = session.get(User, self.created_id)
            assert owner is not None and owner.email == RECIPIENT and verify_password(self.password, owner.hashed_password), 'SQL owner mismatch'
        old_token = self.login()
        self.step = 'gmail_forgot_password'
        challenge, code = self.issue()
        verified = self.request('POST', 'password-reset/verify-otp', {'challenge_id': challenge, 'otp': code})
        grant = verified['verification_token']
        self.keys.add(self.store.grant_key(grant))
        self.password = 'Stage-' + secrets.token_urlsafe(28)
        self.request('POST', 'reset-password', {'verification_token': grant, 'new_password': self.password}, expected=204)
        self.request('GET', 'me', token=old_token, expected=401)
        changed_token = self.login()
        self.step = 'gmail_change_password'
        challenge, code = self.issue(token=changed_token)
        verified = self.request('POST', 'change-password/verify-otp', {'challenge_id': challenge, 'otp': code}, token=changed_token)
        grant = verified['verification_token']
        self.keys.add(self.store.grant_key(grant))
        self.password = 'Stage-' + secrets.token_urlsafe(28)
        self.request('POST', 'change-password', {'verification_token': grant, 'new_password': self.password}, token=changed_token, expected=204)
        self.request('GET', 'me', token=changed_token, expected=401)
        self.login()
        assert self.issue_calls == 2, 'Unexpected outbound request count'
        self.step = 'complete'

    def cleanup(self):
        self.assert_database()
        # If registration succeeded but its HTTP response was lost, establish
        # ownership with the unpredictable original password before cleanup.
        if self.created_id is None and self.registration_attempted:
            with Session(self.engine) as session:
                user = session.scalar(select(User).where(User.email == RECIPIENT))
                if user is not None and verify_password(self.original_password, user.hashed_password):
                    self.created_id = user.id
        if self.created_id is not None:
            with self.engine.begin() as connection:
                result = connection.execute(text('UPDATE users SET is_active=0,auth_version=auth_version+1 WHERE id=:id AND email=:email'),
                                             {'id': self.created_id, 'email': RECIPIENT})
                assert result.rowcount == 1, 'Owned account cleanup mismatch'
            if self.keys:
                self.redis.delete(*self.keys)
            self.cleaned = True
        self.redis.close()
        self.engine.dispose()


def main():
    test = None
    failure = None
    blocked = False
    try:
        test = GmailOtpUat()
        test.run()
    except Blocked as exc:
        failure = str(exc)  # Only fixed non-sensitive policy labels are raised.
        blocked = True
    except Exception as exc:
        failure = type(exc).__name__
    finally:
        if test is not None:
            try:
                test.cleanup()
            except Exception as exc:
                failure = failure or 'Cleanup' + type(exc).__name__
                blocked = False
        print(json.dumps({'status': 'blocked' if blocked else 'failed' if failure else 'passed',
                          'failure': failure, 'step': test.step if test else 'guards',
                          'auth_flows': test.statuses if test else [],
                          'outbound_otp_requests': test.issue_calls if test else 0,
                          'own_account_deactivated': test.cleaned if test else False,
                          'external_delivery_requires_gateway_success': True,
                          'gateway_armed_by_script': False}))
    return 1 if failure else 0


if __name__ == '__main__':
    sys.exit(main())
