import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import gmail_uat
from member_mail import MemberGateway

MESSAGE = b'From: wrong@example.test\r\nTo: wrong@example.test\r\nX-RiskDesk-Purpose: password_change\r\nSubject: OTP\r\n\r\nPrivate verification message'


class MemberMailTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.secret = self.root / 'secret.json'
        self.secret.write_text(json.dumps(dict(username=gmail_uat.SENDER, password='test-password', recipient='old@example.org')))
        self.secret.chmod(0o400)
        self.now = 100000
        self.gateway = MemberGateway(self.root, self.secret, now=lambda: self.now)
        for name, replacement in [('gmail_uat.validate_secret_permissions', None)]:
            mock = patch(name); mock.start(); self.addCleanup(mock.stop)
        env = patch.dict(os.environ, {'ENV': 'staging', 'STAGING_MAIL_MODE': 'members_otp'})
        env.start(); self.addCleanup(env.stop)
        smtp = patch('gmail_uat.smtplib.SMTP')
        self.smtp = smtp.start().return_value.__enter__.return_value
        self.smtp.sendmail.return_value = {}
        self.addCleanup(smtp.stop)

    def test_any_real_recipient_not_only_old_uat_allowlist(self):
        self.gateway.boot()
        for recipient in ['first@gmail.com', 'second@outlook.com']:
            self.assertIsNone(self.gateway.forward([recipient], MESSAGE))
            self.assertEqual(self.smtp.sendmail.call_args.args[1], [recipient])
            self.assertIn(('To: ' + recipient).encode(), self.smtp.sendmail.call_args.args[2])
        self.assertEqual(self.gateway.status()['daily_attempts'], 2)
        self.assertEqual(self.gateway.status()['delivered'], 2)

    def test_restart_preserves_mode_and_counters(self):
        self.gateway.forward(['first@gmail.com'], MESSAGE)
        other = MemberGateway(self.root, self.secret, now=lambda: self.now)
        other.boot()
        self.assertTrue(other.status()['active'])
        self.assertEqual(other.status()['daily_attempts'], 1)

    def test_synthetic_addresses_and_non_otp_remain_capture_only(self):
        self.assertTrue(self.gateway.should_capture(['fixture@example.test'], MESSAGE))
        self.assertTrue(self.gateway.should_capture(['first@gmail.com'], MESSAGE.replace(b'password_change', b'invitation')))
        self.assertIsNone(self.gateway.forward(['fixture@example.test'], MESSAGE))
        self.smtp.sendmail.assert_not_called()

    def test_recipient_hourly_limit_shared_across_password_purposes(self):
        for _ in range(5):
            self.assertIsNone(self.gateway.forward(['first@gmail.com'], MESSAGE))
        self.assertTrue(self.gateway.forward(['first@gmail.com'], MESSAGE.replace(b'password_change', b'password_reset')).startswith('451'))
        self.assertEqual(self.gateway.status()['daily_attempts'], 5)
        self.assertIsNone(self.gateway.forward(['second@gmail.com'], MESSAGE))
        self.now += 3600
        self.assertIsNone(self.gateway.forward(['first@gmail.com'], MESSAGE))

    def test_daily_budget_and_no_refund_after_failure(self):
        self.smtp.login.side_effect = OSError('secret error')
        self.assertTrue(self.gateway.forward(['first@gmail.com'], MESSAGE).startswith('451'))
        self.assertEqual(self.gateway.status()['daily_attempts'], 1)
        self.smtp.login.side_effect = None
        self.gateway.DAILY_LIMIT = 2
        self.assertIsNone(self.gateway.forward(['second@gmail.com'], MESSAGE))
        self.assertTrue(self.gateway.forward(['third@gmail.com'], MESSAGE).startswith('451'))
        self.now += 86400
        self.assertIsNone(self.gateway.forward(['third@gmail.com'], MESSAGE))

    def test_multiple_recipients_fail_and_status_has_no_addresses_or_secrets(self):
        self.assertTrue(self.gateway.forward(['first@gmail.com', 'second@gmail.com'], MESSAGE).startswith('451'))
        self.assertIsNone(self.gateway.forward(['first@gmail.com'], MESSAGE))
        text = json.dumps(self.gateway.status()) + self.gateway.path.read_text()
        for secret in ['first@gmail.com', 'test-password', 'Private verification message']:
            self.assertNotIn(secret, text)

    def test_production_test_env_and_invalid_config_refused(self):
        for env in ['production', 'test']:
            with patch.dict(os.environ, {'ENV': env}):
                with self.assertRaises(gmail_uat.PolicyError):
                    self.gateway.boot()
                self.assertTrue(self.gateway.forward(['first@gmail.com'], MESSAGE).startswith('451'))
        self.gateway.path.write_text('{broken')
        self.assertTrue(self.gateway.forward(['first@gmail.com'], MESSAGE).startswith('451'))

    def test_factory_default_capture_and_explicit_staging_members(self):
        with patch.dict(os.environ, {'STAGING_MAIL_MODE': 'capture'}):
            self.assertIs(type(gmail_uat.create_gateway(self.root)), gmail_uat.Gateway)
        self.assertIsInstance(gmail_uat.create_gateway(self.root), MemberGateway)

    def test_hourly_global_and_daily_recipient_budgets(self):
        self.gateway.HOURLY_LIMIT = 2
        self.gateway.forward(['first@gmail.com'], MESSAGE)
        self.gateway.forward(['second@gmail.com'], MESSAGE)
        self.assertTrue(self.gateway.forward(['third@gmail.com'], MESSAGE).startswith('451'))
        self.now += 3600
        self.gateway.HOURLY_LIMIT = 40
        self.gateway.RECIPIENT_DAILY_LIMIT = 2
        self.assertIsNone(self.gateway.forward(['first@gmail.com'], MESSAGE))
        self.assertTrue(self.gateway.forward(['first@gmail.com'], MESSAGE).startswith('451'))

    def test_concurrent_attempts_and_upstream_refusal(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: self.gateway.forward(['first@gmail.com'], MESSAGE), range(8)))
        self.assertEqual(results.count(None), 5)
        self.assertEqual(self.gateway.status()['daily_attempts'], 5)
        self.smtp.sendmail.return_value = {'second@gmail.com': (550, b'refused')}
        self.assertTrue(self.gateway.forward(['second@gmail.com'], MESSAGE).startswith('451'))
        self.assertEqual(self.gateway.status()['delivered'], 5)

    def test_real_otp_bypasses_full_capture_mailbox_and_never_stores_body(self):
        import importlib.util
        import sys
        from types import SimpleNamespace
        spec = importlib.util.spec_from_file_location('member_capture_test', Path(__file__).with_name('capture_mail.py'))
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'smtpd': SimpleNamespace(SMTPServer=object), 'asyncore': SimpleNamespace()}):
            spec.loader.exec_module(module)
        module.ROOT = self.root
        module.GATEWAY = self.gateway
        for n in range(100):
            (self.root / f'{n}.json').write_text('{}')
        instance = object.__new__(module.Capture)
        self.assertIsNone(instance.process_message(None, 'sender', ['first@gmail.com'], MESSAGE))
        self.assertEqual(len(list(self.root.glob('[0-9]*.json'))), 100)
        self.assertFalse(any('Private verification message' in p.read_text() for p in self.root.glob('*.json')))
        self.assertTrue(instance.process_message(None, 'sender', ['fixture@example.test'], MESSAGE).startswith('452'))

    def test_duplicate_purpose_and_unknown_mode_refused(self):
        data = MESSAGE.replace(b'Subject:', b'X-RiskDesk-Purpose: password_reset\r\nSubject:')
        self.assertTrue(self.gateway.forward(['first@gmail.com'], data).startswith('451'))
        with patch.dict(os.environ, {'STAGING_MAIL_MODE': 'invalid'}):
            with self.assertRaises(gmail_uat.PolicyError):
                gmail_uat.create_gateway(self.root)


if __name__ == '__main__':
    unittest.main()
