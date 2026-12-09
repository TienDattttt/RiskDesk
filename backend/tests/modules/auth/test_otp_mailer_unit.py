import ssl
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from app.core import mailer

class OtpMailTests(unittest.TestCase):
    def settings(self):
        return SimpleNamespace(smtp_configured=True, smtp_from_email='riskdesksupport@gmail.com', smtp_from_name='RiskDesk', smtp_username=None, smtp_password=None, smtp_host='smtp.gmail.com', smtp_port=587, smtp_use_ssl=False, smtp_use_tls=True, smtp_timeout_seconds=10, app_public_url='https://staging.example.test')

    def test_vietnamese_otp_message_and_verified_tls(self):
        client = MagicMock()
        with patch.object(mailer.smtplib, 'SMTP') as smtp:
            smtp.return_value.__enter__.return_value = client
            self.assertTrue(mailer.send_password_otp_email(self.settings(), to_email='member@example.test', full_name='<Tên>', otp='012345', purpose='password_reset'))
        message = client.send_message.call_args.args[0]
        self.assertEqual(message['From'], 'RiskDesk <riskdesksupport@gmail.com>')
        self.assertEqual(message['X-RiskDesk-Purpose'], 'password_reset')
        self.assertIn('012345', message.get_body(preferencelist=('plain',)).get_content())
        self.assertIn('5 phút', message.get_body(preferencelist=('plain',)).get_content())
        self.assertIn('&lt;Tên&gt;', message.get_body(preferencelist=('html',)).get_content())
        context = client.starttls.call_args.kwargs['context']
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_guidance_has_no_reset_token_link(self):
        with patch.object(mailer, 'send_email', return_value=True) as send:
            self.assertTrue(mailer.send_password_recovery_guidance(self.settings(), to_email='member@example.test', full_name='Tên'))
        text = send.call_args.kwargs['body_text']
        self.assertIn('#/forgot-password', text)
        self.assertNotIn('token=', text)

    def test_bad_otp_format_never_sends(self):
        with patch.object(mailer, 'send_email') as send:
            with self.assertRaises(ValueError):
                mailer.send_password_otp_email(self.settings(), to_email='member@example.test', full_name='Tên', otp='bad', purpose='password_reset')
            send.assert_not_called()

if __name__ == '__main__':
    unittest.main()
