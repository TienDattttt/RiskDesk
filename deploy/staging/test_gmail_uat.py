import json
import os
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import patch

import gmail_uat


OTP = b'From: Unsafe <other@example.org>\r\nTo: approved@example.org\r\nX-RiskDesk-Purpose: password_change\r\nSubject: Test\r\n\r\nTest OTP'


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / 'config.json'
        self.config.write_text(json.dumps(dict(username='riskdesksupport@gmail.com', password='fake-test-only', recipient='approved@example.org')))
        self.config.chmod(0o400)
        self.clock = 1000
        self.gateway = gmail_uat.Gateway(self.root, self.config, now=lambda: self.clock)
        self.permissions = patch('gmail_uat.validate_secret_permissions')
        self.permissions.start()
        self.addCleanup(self.permissions.stop)
        self.env = patch.dict(os.environ, {'ENV': 'staging'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.smtp = patch('gmail_uat.smtplib.SMTP')
        self.client = self.smtp.start().return_value.__enter__.return_value
        self.client.sendmail.return_value = {}
        self.addCleanup(self.smtp.stop)

    def send(self, recipients=None, data=OTP):
        return self.gateway.forward(recipients or ['approved@example.org'], data)

    def test_default_capture_and_non_staging_refused(self):
        self.assertIsNone(self.send())
        self.assertFalse(self.gateway.status()['active'])
        with patch.dict(os.environ, {'ENV': 'production'}):
            with self.assertRaises(gmail_uat.PolicyError):
                self.gateway.enable()

    def test_ci_test_environment_boots_capture_without_secret(self):
        self.config.chmod(0o600)
        self.config.unlink()
        with patch.dict(os.environ, {'ENV': 'test'}):
            self.gateway.boot()
            self.assertIsNone(self.send())
            self.assertFalse(self.gateway.status()['active'])
            with self.assertRaises(gmail_uat.PolicyError):
                self.gateway.enable()

    def test_budget_persists_and_fourth_send_is_rejected(self):
        self.gateway.enable()
        for _ in range(3):
            self.assertIsNone(self.send())
        self.assertEqual(self.gateway.status()['attempts'], 3)
        self.assertFalse(self.gateway.status()['active'])
        self.assertTrue(self.send().startswith('451'))
        other = gmail_uat.Gateway(self.root, self.config)
        with self.assertRaises(gmail_uat.PolicyError):
            other.enable()
        other.enable(new_session=True)
        self.assertEqual(other.status()['attempts'], 0)

    def test_restart_disables_without_refunding_or_implicit_rearm(self):
        self.gateway.enable()
        self.send()
        self.gateway.boot()
        self.assertFalse(self.gateway.status()['active'])
        self.assertEqual(self.gateway.status()['attempts'], 1)
        with self.assertRaises(gmail_uat.PolicyError):
            self.gateway.enable()

    def test_expiry_and_disable(self):
        self.gateway.enable()
        self.clock = 1601
        self.assertFalse(self.gateway.status()['active'])
        self.assertTrue(self.send().startswith('451'))
        self.gateway.disable()
        self.assertFalse(self.gateway.status()['active'])

    def test_only_exact_single_recipient_and_otp_forward(self):
        self.gateway.enable()
        for recipients in [['other@example.org'], ['approved@example.org', 'other@example.org'], ['approved@example.org', 'approved@example.org']]:
            self.send(recipients)
        self.send(data=OTP.replace(b'password_change', b'invitation'))
        self.send(data=OTP.replace(b'X-RiskDesk-Purpose: password_change\r\n', b''))
        self.assertEqual(self.gateway.status()['attempts'], 0)

    def test_tls_validation_sender_and_failure_count(self):
        self.gateway.enable()
        self.client.starttls.side_effect = ssl.SSLError('private failure')
        self.assertEqual(self.send(), '451 Supervised staging delivery failed')
        self.assertEqual(self.gateway.status()['attempts'], 1)
        context = self.client.starttls.call_args.kwargs['context']
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.client.starttls.side_effect = None
        self.send()
        args = self.client.sendmail.call_args.args
        self.assertEqual(args[0], 'riskdesksupport@gmail.com')
        self.assertEqual(args[1], ['approved@example.org'])
        self.assertIn(b'From: RiskDesk <riskdesksupport@gmail.com>', args[2])

    def test_auth_failure_and_recipient_refusal_are_failures(self):
        self.gateway.enable()
        self.client.login.side_effect = OSError('private credentials')
        self.assertTrue(self.send().startswith('451'))
        self.client.login.side_effect = None
        self.client.sendmail.return_value = {'approved@example.org': (550, b'rejected')}
        self.assertTrue(self.send().startswith('451'))
        self.assertEqual(self.gateway.status()['attempts'], 2)

    def test_empty_secret_and_corrupt_policy_fail_closed(self):
        self.config.chmod(0o600)
        self.config.write_text(json.dumps(dict(username='riskdesksupport@gmail.com', password='', recipient='approved@example.org')))
        with self.assertRaises(gmail_uat.PolicyError):
            self.gateway.enable()
        (self.root / '.gmail-uat-session.json').write_text('{broken')
        with self.assertRaises(gmail_uat.PolicyError):
            self.gateway.enable(new_session=True)

    def test_status_exposes_only_counts_and_expiry(self):
        self.gateway.enable()
        self.assertEqual(set(self.gateway.status()), {'active', 'attempts', 'budget', 'expires_at'})
        with self.assertRaises(gmail_uat.PolicyError):
            self.gateway.enable(new_session=True)

    def test_permissions_require_owner_and_private_regular_file(self):
        self.permissions.stop()
        from types import SimpleNamespace
        for mode, uid in [(0o100400, 0), (0o100440, 10001), (0o120400, 10001)]:
            with self.assertRaises(gmail_uat.PolicyError):
                gmail_uat.validate_secret_permissions(SimpleNamespace(st_mode=mode, st_uid=uid))
        gmail_uat.validate_secret_permissions(SimpleNamespace(st_mode=0o100400, st_uid=10001))

    def test_concurrent_attempts_cannot_exceed_budget(self):
        from concurrent.futures import ThreadPoolExecutor
        self.gateway.enable()
        with ThreadPoolExecutor(max_workers=5) as executor:
            results = list(executor.map(lambda _: self.send(), range(5)))
        self.assertEqual(results.count(None), 3)
        self.assertEqual(sum(result is not None and result.startswith('451') for result in results), 2)
        self.assertEqual(self.gateway.status()['attempts'], 3)

    def test_failed_delivery_reserves_budget_before_network(self):
        self.gateway.enable()
        counts = []
        def fail_login(*args):
            counts.append(json.loads((self.root / '.gmail-uat-session.json').read_text())['attempts'])
            raise OSError('secret response must stay private')
        self.client.login.side_effect = fail_login
        for _ in range(3):
            self.assertEqual(self.send(), '451 Supervised staging delivery failed')
        self.assertEqual(counts, [1, 2, 3])
        self.assertTrue(self.send().startswith('451'))

    def test_ambiguous_or_duplicate_purpose_is_capture_only(self):
        self.gateway.enable()
        self.send(data=OTP.replace(b'Subject:', b'X-RiskDesk-Purpose: password_reset\r\nSubject:'))
        self.assertEqual(self.gateway.status()['attempts'], 0)


if __name__ == '__main__':
    unittest.main()
