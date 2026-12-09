"""OTP contract and real Redis concurrency tests; runs with stdlib unittest.

Uses Redis DB2 from OTP_TEST_REDIS_URL or REDIS_URL; keys are cleaned individually. SQLite is
sufficient here because the store's races run in Redis; SQL locking keeps
its separate SQL Server integration coverage in test_auth.py.
"""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException
import asyncio
import json
from redis import Redis
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.dialects.mssql import BIT, DATETIME2
from sqlalchemy.ext.compiler import compiles
from app.db.base import utc_timestamp

@compiles(BIT, 'sqlite')
def sqlite_bit(element, compiler, **kw):
    return 'BOOLEAN'

@compiles(DATETIME2, 'sqlite')
def sqlite_datetime(element, compiler, **kw):
    return 'DATETIME'

@compiles(utc_timestamp, 'sqlite')
def sqlite_now(element, compiler, **kw):
    return 'CURRENT_TIMESTAMP'

from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.exceptions import register_exception_handlers
from app.db.session import get_db_session
from app.modules.auth.router import router
from app.modules.users.models import AccountToken, User


class TestClient:
    def __init__(self, app):
        self.app = app

    def close(self):
        pass

    def post(self, path, *, json=None, headers=None):
        payload = __import__('json').dumps(json).encode()
        events = []
        sent = False
        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {'type': 'http.request', 'body': payload, 'more_body': False}
            await asyncio.Future()
        async def send(event):
            events.append(event)
        scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'},
                 'http_version': '1.1', 'method': 'POST', 'scheme': 'http',
                 'path': path, 'raw_path': path.encode(), 'query_string': b'',
                 'headers': [(b'content-type', b'application/json')] + [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
                 'client': ('127.0.0.1', 12345), 'server': ('test', 80)}
        asyncio.run(self.app(scope, receive, send))
        status = next(event['status'] for event in events if event['type'] == 'http.response.start')
        content = b''.join(event.get('body', b'') for event in events if event['type'] == 'http.response.body')
        return SimpleNamespace(status_code=status, text=content.decode(), json=lambda: __import__('json').loads(content))


class PasswordOtpTests(unittest.TestCase):
    def setUp(self):
        from urllib.parse import urlsplit, urlunsplit
        source = os.environ.get('OTP_TEST_REDIS_URL') or os.environ['REDIS_URL']
        parsed = urlsplit(source)
        self.redis = Redis.from_url(urlunsplit(parsed._replace(path='/2')), decode_responses=True)
        self.assertGreaterEqual(int(self.redis.connection_pool.connection_kwargs['db']), 1)
        self.tracked_keys = set()
        original_eval = self.redis.eval
        def tracked_eval(script, count, *args):
            self.tracked_keys.update(args[:count])
            return original_eval(script, count, *args)
        self.redis.eval = tracked_eval
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        User.__table__.create(self.engine)
        AccountToken.__table__.create(self.engine)
        self.settings = Settings(_env_file=None, env='test', jwt_secret='otp-test-secret-not-used-outside-isolated-tests')
        app = FastAPI()
        app.state.settings = self.settings
        app.state.redis = self.redis
        app.include_router(router)
        register_exception_handlers(app)
        @app.middleware('http')
        async def request_id(request, call_next):
            request.state.request_id = 'otp-unittest'
            return await call_next(request)
        def session():
            with Session(self.engine) as db:
                yield db
        app.dependency_overrides[get_db_session] = session
        self.client = TestClient(app)
        self.email = f'{uuid4().hex}@example.test'

    def tearDown(self):
        self.client.close()
        self.engine.dispose()
        if self.tracked_keys:
            self.redis.delete(*self.tracked_keys)
        self.redis.close()

    def test_unknown_email_has_opaque_challenge_without_debug_credentials(self):
        response = self.client.post('/api/v1/auth/forgot-password', json={'email': self.email})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(set(body), {'message', 'challenge_id', 'expires_in', 'resend_after'})
        self.assertEqual(body['expires_in'], 300)
        self.assertEqual(body['resend_after'], 60)
        self.assertGreaterEqual(len(body['challenge_id']), 32)
        result = self.client.post('/api/v1/auth/password-reset/verify-otp', json={'challenge_id': body['challenge_id'], 'otp': '000000'})
        self.assertEqual(result.status_code, 400, result.text)


    def store(self):
        from app.modules.auth.otp import PasswordOtpStore
        return PasswordOtpStore(self.redis, self.settings)

    def issue(self, purpose='password_reset', binding='', uid=71, version=3):
        return self.store().issue(email=self.email, user_id=uid, auth_version=version, purpose=purpose, binding=binding)

    def test_correct_code_is_one_use_and_grant_is_single_use(self):
        store = self.store()
        challenge, otp = self.issue()
        self.assertRegex(otp, r'^\d{6}$')
        grant = store.verify(challenge, otp, purpose='password_reset', binding='')
        with self.assertRaises(HTTPException) as invalid:
            store.verify(challenge, otp, purpose='password_reset', binding='')
        self.assertEqual(invalid.exception.status_code, 400)
        data = store.peek_grant(grant, purpose='password_reset', binding='')
        self.assertEqual((data['user_id'], data['auth_version']), (71, 3))
        store.consume_grant(grant, data)
        with self.assertRaises(HTTPException) as reused:
            store.peek_grant(grant, purpose='password_reset', binding='')
        self.assertEqual(reused.exception.status_code, 400)

    def test_five_wrong_attempts_lock_account_even_after_cooldown_and_resend(self):
        store = self.store()
        challenge, otp = self.issue()
        wrong = '000000' if otp != '000000' else '111111'
        for _ in range(5):
            with self.assertRaises(HTTPException):
                store.verify(challenge, wrong, purpose='password_reset', binding='')
        self.redis.delete(store.account_key(self.email, 'password_reset') + ':cooldown')
        replacement, new_otp = self.issue()
        self.assertIsNone(new_otp)
        _, _, _, resend_after = store.issue(email=self.email, user_id=71, auth_version=3,
                                            purpose='password_reset', include_ttl=True)
        self.assertTrue(800 <= resend_after <= 900, resend_after)
        with self.assertRaises(HTTPException) as locked:
            store.verify(challenge, otp, purpose='password_reset', binding='')
        self.assertEqual(locked.exception.status_code, 400)

    def test_cooldown_and_latest_code_are_shared_across_requests(self):
        store = self.store()
        first, old_otp = self.issue()
        again, otp = self.issue()
        self.assertEqual(again, first)
        self.assertIsNone(otp)
        self.redis.delete(store.account_key(self.email, 'password_reset') + ':cooldown')
        latest, new_otp = self.issue()
        self.assertNotEqual(first, latest)
        with self.assertRaises(HTTPException):
            store.verify(first, old_otp, purpose='password_reset', binding='')
        self.assertTrue(store.verify(latest, new_otp, purpose='password_reset', binding=''))

    def test_expired_challenge_and_expired_grant_are_rejected(self):
        store = self.store()
        challenge, otp = self.issue()
        self.redis.delete(store.challenge_key(challenge))
        with self.assertRaises(HTTPException):
            store.verify(challenge, otp, purpose='password_reset', binding='')
        self.email = f'{uuid4().hex}@example.test'
        challenge, otp = self.issue()
        grant = store.verify(challenge, otp, purpose='password_reset', binding='')
        self.redis.delete(store.grant_key(grant))
        with self.assertRaises(HTTPException):
            store.peek_grant(grant, purpose='password_reset', binding='')

    def test_purpose_and_session_binding_cannot_be_swapped(self):
        store = self.store()
        challenge, otp = self.issue(purpose='change_password', binding='session-one')
        for purpose, binding in [('password_reset', ''), ('change_password', 'session-two')]:
            with self.assertRaises(HTTPException):
                store.verify(challenge, otp, purpose=purpose, binding=binding)
        grant = store.verify(challenge, otp, purpose='change_password', binding='session-one')
        with self.assertRaises(HTTPException):
            store.peek_grant(grant, purpose='change_password', binding='session-two')
        with self.assertRaises(HTTPException):
            store.peek_grant(grant, purpose='password_reset', binding='session-one')

    def test_concurrent_issue_and_verify_have_one_winner(self):
        store = self.store()
        with ThreadPoolExecutor(max_workers=8) as pool:
            issued = list(pool.map(lambda _: self.issue(), range(8)))
        self.assertEqual(sum(code is not None for _, code in issued), 1)
        self.assertEqual(len(set(challenge for challenge, _ in issued)), 1)
        challenge, otp = next(pair for pair in issued if pair[1] is not None)
        def verify(_):
            try:
                return store.verify(challenge, otp, purpose='password_reset', binding='')
            except HTTPException as exc:
                self.assertEqual(exc.status_code, 400)
                return None
        with ThreadPoolExecutor(max_workers=8) as pool:
            verified = list(pool.map(verify, range(8)))
        self.assertEqual(sum(token is not None for token in verified), 1)
        grant = next(value for value in verified if value is not None)
        data = store.peek_grant(grant, purpose='password_reset', binding='')
        def consume(_):
            try:
                store.consume_grant(grant, data)
                return True
            except HTTPException as exc:
                self.assertEqual(exc.status_code, 400)
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(consume, range(8))), 1)

    def test_secrets_are_not_stored_plaintext_and_legacy_payload_is_rejected(self):
        store = self.store()
        challenge, otp = self.issue()
        raw = self.redis.get(store.challenge_key(challenge))
        self.assertNotIn(otp, raw)
        grant = store.verify(challenge, otp, purpose='password_reset', binding='')
        self.assertNotIn(grant, self.redis.get(store.grant_key(grant)))
        response = self.client.post('/api/v1/auth/reset-password', json={'token': 'legacy-secret', 'new_password': 'Replacement-Password-1'})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn('legacy-secret', response.text)



    def account(self):
        from app.core.security import hash_password, create_access_token
        with Session(self.engine) as db:
            user = User(email=self.email, full_name='OTP Test', role='analyst', hashed_password=hash_password('Original-Password-1'))
            db.add(user)
            db.commit()
            db.refresh(user)
            return user.id, {'Authorization': 'Bearer ' + create_access_token(str(user.id), self.settings, auth_version=0)}

    def capture_mail(self, settings, **delivery):
        self.assertIn(delivery['purpose'], {'password_reset', 'password_change'})
        self.delivery = delivery
        return True

    def test_reset_rechecks_version_invalidates_legacy_tokens_and_revokes_sessions(self):
        from datetime import datetime, timedelta
        from app.core.security import verify_password
        uid, headers = self.account()
        with Session(self.engine) as db:
            db.add(AccountToken(user_id=uid, purpose='password_reset', token_hash='a'*64, expires_at=datetime.now()+timedelta(hours=1)))
            db.commit()
        with patch('app.modules.auth.router.send_password_otp_email', side_effect=self.capture_mail):
            response = self.client.post('/api/v1/auth/forgot-password', json={'email': self.email})
        self.assertEqual(response.status_code, 200, response.text)
        challenge = response.json()['challenge_id']
        result = self.client.post('/api/v1/auth/password-reset/verify-otp', json={'challenge_id': challenge, 'otp': self.delivery['otp']})
        self.assertEqual(result.status_code, 200, result.text)
        grant = result.json()['verification_token']
        body = {'verification_token': grant, 'new_password': 'Replacement-Password-2'}
        with patch('app.modules.auth.service.acquire_transaction_lock', return_value=True):
            result = self.client.post('/api/v1/auth/reset-password', json=body)
        self.assertEqual(result.status_code, 204, result.text)
        self.assertEqual(self.client.post('/api/v1/auth/reset-password', json=body).status_code, 400)
        with Session(self.engine) as db:
            user = db.get(User, uid)
            self.assertEqual(user.auth_version, 1)
            self.assertTrue(verify_password('Replacement-Password-2', user.hashed_password))
            self.assertIsNotNone(db.query(AccountToken).one().used_at)
        self.assertEqual(self.client.post('/api/v1/auth/change-password/request-otp', headers=headers, json={'current_password': 'Original-Password-1'}).status_code, 401)

    def test_changed_version_cannot_save_verified_grant(self):
        uid, headers = self.account()
        store = self.store()
        challenge, otp = self.issue(uid=uid, version=0)
        grant = store.verify(challenge, otp, purpose='password_reset', binding='')
        with Session(self.engine) as db:
            db.get(User, uid).auth_version += 1
            db.commit()
        with patch('app.modules.auth.service.acquire_transaction_lock', return_value=True):
            result = self.client.post('/api/v1/auth/reset-password', json={'verification_token': grant, 'new_password': 'Replacement-Password-2'})
        self.assertEqual(result.status_code, 400, result.text)

    def test_change_requires_current_password_code_and_same_session(self):
        uid, headers = self.account()
        route = '/api/v1/auth/change-password/request-otp'
        self.assertEqual(self.client.post(route, json={'current_password': 'Original-Password-1'}).status_code, 401)
        self.assertEqual(self.client.post(route, headers=headers, json={'current_password': 'wrong'}).status_code, 400)
        self.assertEqual(self.client.post('/api/v1/auth/change-password', headers=headers, json={'current_password': 'Original-Password-1', 'new_password': 'Replacement-Password-2'}).status_code, 422)
        with patch('app.modules.auth.router.send_password_otp_email', side_effect=self.capture_mail):
            result = self.client.post(route, headers=headers, json={'current_password': 'Original-Password-1'})
        self.assertEqual(result.status_code, 200, result.text)
        body = {'challenge_id': result.json()['challenge_id'], 'otp': self.delivery['otp']}
        from app.core.security import create_access_token
        other_session = {'Authorization': 'Bearer ' + create_access_token(str(uid), self.settings, auth_version=0)}
        verify_route = '/api/v1/auth/change-password/verify-otp'
        self.assertEqual(self.client.post(verify_route, headers=other_session, json=body).status_code, 400)
        result = self.client.post(verify_route, headers=headers, json=body)
        self.assertEqual(result.status_code, 200, result.text)
        grant = result.json()['verification_token']
        save_body = {'verification_token': grant, 'new_password': 'Replacement-Password-2'}
        self.assertEqual(self.client.post('/api/v1/auth/change-password', headers=other_session, json=save_body).status_code, 400)
        with patch('app.modules.auth.service.acquire_transaction_lock', return_value=True):
            result = self.client.post('/api/v1/auth/change-password', headers=headers, json=save_body)
        self.assertEqual(result.status_code, 204, result.text)

    def test_mail_failure_is_generic_for_forgot_and_explicit_for_change(self):
        uid, headers = self.account()
        with patch('app.modules.auth.router.send_password_otp_email', return_value=False):
            known = self.client.post('/api/v1/auth/forgot-password', json={'email': self.email})
            missing = self.client.post('/api/v1/auth/forgot-password', json={'email': f'{uuid4().hex}@example.test'})
            change = self.client.post('/api/v1/auth/change-password/request-otp', headers=headers, json={'current_password': 'Original-Password-1'})
        self.assertEqual(known.status_code, 200)
        self.assertEqual(missing.status_code, 200)
        self.assertEqual(set(known.json()), set(missing.json()))
        self.assertEqual(known.json()['message'], missing.json()['message'])
        self.assertEqual(change.status_code, 503)
        again = self.client.post('/api/v1/auth/forgot-password', json={'email': self.email})
        self.assertEqual(known.json()['challenge_id'], again.json()['challenge_id'])
        self.assertEqual(set(known.json()), set(again.json()))

    def test_redis_failure_fails_closed_without_credential_in_response(self):
        from redis.exceptions import ConnectionError
        with patch.object(self.redis, 'eval', side_effect=ConnectionError('private-diagnostic')):
            result = self.client.post('/api/v1/auth/forgot-password', json={'email': self.email})
        self.assertEqual(result.status_code, 503)
        self.assertNotIn('private-diagnostic', result.text)
        self.assertNotIn(self.email, result.text)


    def test_concurrent_wrong_attempts_stop_at_five_and_preserve_account_lock(self):
        store = self.store()
        challenge, otp = self.issue()
        wrong = '000000' if otp != '000000' else '111111'
        def attempt(_):
            with self.assertRaises(HTTPException):
                store.verify(challenge, wrong, purpose='password_reset', binding='')
        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(attempt, range(20)))
        attempts = store.account_key(self.email, 'password_reset') + ':attempts'
        self.assertEqual(int(self.redis.get(attempts)), 5)
        self.assertGreater(self.redis.ttl(attempts), 800)
        with self.assertRaises(HTTPException):
            store.verify(challenge, otp, purpose='password_reset', binding='')

    def test_code_for_another_account_and_new_request_cannot_reuse_verified_grant(self):
        store = self.store()
        with patch('app.modules.auth.otp.secrets.randbelow', return_value=123456):
            first, first_otp = self.issue()
        first_email = self.email
        self.email = f'{uuid4().hex}@example.test'
        with patch('app.modules.auth.otp.secrets.randbelow', return_value=654321):
            second, second_otp = self.issue()
        with self.assertRaises(HTTPException):
            store.verify(first, second_otp, purpose='password_reset', binding='')
        grant = store.verify(first, first_otp, purpose='password_reset', binding='')
        self.redis.delete(store.account_key(first_email, 'password_reset') + ':cooldown')
        self.email = first_email
        self.issue()
        with self.assertRaises(HTTPException):
            store.peek_grant(grant, purpose='password_reset', binding='')
        self.assertTrue(store.verify(second, second_otp, purpose='password_reset', binding=''))

    def test_wrong_owner_cannot_verify_or_save_even_with_matching_session_binding(self):
        from jose import jwt
        uid, headers = self.account()
        binding = jwt.get_unverified_claims(headers['Authorization'].split()[1])['jti']
        store = self.store()
        challenge, otp = self.issue(uid=uid+1, version=0, purpose='change_password', binding=binding)
        result = self.client.post('/api/v1/auth/change-password/verify-otp', headers=headers, json={'challenge_id': challenge, 'otp': otp})
        self.assertEqual(result.status_code, 400)
        grant = store.verify(challenge, otp, purpose='change_password', binding=binding)
        result = self.client.post('/api/v1/auth/change-password', headers=headers, json={'verification_token': grant, 'new_password': 'Replacement-Password-2'})
        self.assertEqual(result.status_code, 400)

    def test_inactive_and_unactivated_accounts_get_same_public_challenge_contract(self):
        uid, headers = self.account()
        with Session(self.engine) as db:
            db.get(User, uid).is_active = False
            db.commit()
        with patch('app.modules.auth.router.send_password_otp_email', side_effect=AssertionError('Must not send')):
            inactive = self.client.post('/api/v1/auth/forgot-password', json={'email': self.email})
            with Session(self.engine) as db:
                user = db.get(User, uid)
                user.is_active = True
                user.password_set_at = None
                db.commit()
            unactivated = self.client.post('/api/v1/auth/forgot-password', json={'email': self.email})
        self.assertEqual(inactive.status_code, 200)
        self.assertEqual(unactivated.status_code, 200)
        self.assertEqual(set(inactive.json()), {'message', 'challenge_id', 'expires_in', 'resend_after'})
        result = self.client.post('/api/v1/auth/password-reset/verify-otp', json={'challenge_id': inactive.json()['challenge_id'], 'otp': '123456'})
        self.assertEqual(result.status_code, 400)



    def test_resend_response_uses_remaining_challenge_and_cooldown_lifetimes(self):
        first = self.client.post('/api/v1/auth/forgot-password', json={'email': self.email}).json()
        store = self.store()
        self.redis.expire(store.challenge_key(first['challenge_id']), 250)
        self.redis.expire(store.account_key(self.email, 'password_reset'), 250)
        self.redis.expire(store.account_key(self.email, 'password_reset') + ':cooldown', 10)
        second = self.client.post('/api/v1/auth/forgot-password', json={'email': self.email}).json()
        self.assertEqual(second['challenge_id'], first['challenge_id'])
        self.assertTrue(249 <= second['expires_in'] <= 250, second)
        self.assertTrue(9 <= second['resend_after'] <= 10, second)


if __name__ == '__main__':
    unittest.main()
