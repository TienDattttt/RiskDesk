"""Real Redis budgets and production SMTP integration, never send real email."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
from redis import Redis
from redis.exceptions import ConnectionError
from pydantic import ValidationError

from app.core.config import Settings
from app.core.mailer import send_password_otp_email
from app.core.otp_delivery import reserve_otp_delivery
from app.core.smtp_secret import read_smtp_password


class ProductionMailTests(unittest.TestCase):
    def setUp(self):
        self.redis = Redis.from_url(os.environ['REDIS_TEST_URL'], decode_responses=True)
        assert self.redis.connection_pool.connection_kwargs['db'] >= 1
        self.settings = Settings(_env_file=None, env='production',
            database_url='mssql+pyodbc://sql/test?driver=ODBC+Driver+18+for+SQL+Server',
            redis_url=os.environ['REDIS_TEST_URL'], jwt_secret=uuid4().hex + uuid4().hex,
            smtp_host='smtp.gmail.com', smtp_username='riskdesksupport@gmail.com',
            smtp_password='test-only-password')
        self.before=set(self.redis.scan_iter(match='riskdesk:otp-mail:*'))
        self.email='registered@example.org'
        self.now=1800000000
    def tearDown(self):
        keys=set(self.redis.scan_iter(match='riskdesk:otp-mail:*'))-self.before
        if keys: self.redis.delete(*keys)
        self.redis.close()
    def reserve(self,email=None,now=None):
        return reserve_otp_delivery(self.settings,email or self.email,redis=self.redis,now=now or self.now)
    def test_recipient_hourly_and_case_normalization(self):
        for _ in range(5): self.assertTrue(self.reserve())
        self.assertFalse(self.reserve('REGISTERED@EXAMPLE.ORG'))
    def test_daily_budget_survives_new_connection_and_hour(self):
        for hour in range(2):
            for _ in range(5): self.assertTrue(self.reserve(now=self.now+hour*3600))
        self.assertFalse(self.reserve(now=self.now+7200))
        self.assertTrue(self.reserve(now=self.now+86400))
    def test_global_hourly_budget_across_recipients(self):
        for i in range(40): self.assertTrue(self.reserve(f'user{i}@example.org'))
        self.assertFalse(self.reserve('other@example.org'))
    def test_global_daily_budget(self):
        for hour in range(5):
            for i in range(40): self.assertTrue(self.reserve(f'{hour}-{i}@example.org',self.now+hour*3600))
        self.assertFalse(self.reserve('other@example.org',self.now+5*3600))
    def test_atomic_concurrent_last_slot(self):
        from concurrent.futures import ThreadPoolExecutor
        for _ in range(4): self.assertTrue(self.reserve())
        with ThreadPoolExecutor(max_workers=8) as pool:
            result=list(pool.map(lambda _: self.reserve(),range(8)))
        self.assertEqual(sum(result),1)
    def test_environment_separation_and_no_plaintext_keys(self):
        self.assertTrue(self.reserve())
        other=self.settings.model_copy(update={'env':'staging'})
        self.assertTrue(reserve_otp_delivery(other,self.email,redis=self.redis,now=self.now))
        keys=set(self.redis.scan_iter(match='riskdesk:otp-mail:*'))-self.before
        self.assertEqual(len(keys),8)
        self.assertTrue(all(self.email not in key for key in keys))
    def test_redis_failure_fails_closed(self):
        with patch.object(self.redis,'eval',side_effect=ConnectionError('private')):
            self.assertFalse(self.reserve())
    def test_smtp_failure_is_not_refunded_and_purposes_share_budget(self):
        with patch('app.core.mailer.smtplib.SMTP',side_effect=OSError('private')):
            for purpose in ['password_reset','password_change','password_reset','password_change','password_reset']:
                self.assertFalse(send_password_otp_email(self.settings,to_email=self.email,full_name='Test',otp='123456',purpose=purpose))
        with patch('app.core.mailer.smtplib.SMTP') as smtp:
            self.assertFalse(send_password_otp_email(self.settings,to_email=self.email,full_name='Test',otp='123456',purpose='password_reset'))
            smtp.assert_not_called()
    def test_restart_does_not_reset_budget(self):
        for _ in range(5): self.assertTrue(self.reserve())
        with Redis.from_url(self.settings.redis_url) as new_connection:
            self.assertFalse(reserve_otp_delivery(self.settings,self.email,redis=new_connection,now=self.now))
    def test_private_secret_file_and_tls_enforcement(self):
        with tempfile.TemporaryDirectory() as temporary:
            secret=Path(temporary)/'password'
            secret.write_text('test-password\n')
            secret.chmod(0o600)
            self.assertEqual(read_smtp_password(secret),'test-password')
            secret.chmod(0o644)
            with self.assertRaises(ValueError): read_smtp_password(secret)
            link=Path(temporary)/'link'; link.symlink_to(secret)
            with self.assertRaises(OSError): read_smtp_password(link)
        data=self.settings.model_dump();data.update(smtp_use_tls=False,smtp_use_ssl=False)
        with self.assertRaises(ValidationError): Settings(_env_file=None,**data)

if __name__=='__main__': unittest.main()
