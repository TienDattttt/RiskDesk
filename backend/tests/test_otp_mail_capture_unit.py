"""Check private fixture parsing without network, credentials or application imports."""
import json
import os
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from otp_mail_capture import captured_invite, captured_otp


class MailCaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"ENV": "test", "MAIL_CAPTURE_ROOT": self.temp.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.temp.cleanup)

    def write(self, body, purpose=None, recipient="own@example.test", name="fixture.json"):
        message = EmailMessage()
        message['Subject'] = 'RiskDesk verification'
        if purpose:
            message['X-RiskDesk-Purpose'] = purpose
        message.set_content(body)
        Path(self.temp.name, name).write_text(json.dumps({'sender': 'noreply@example.test',
              'recipients': [recipient], 'message': message.as_string()}), encoding='utf-8')

    def test_invite_accepts_absolute_and_relative_hash_activation_links(self):
        for link in ['https://riskdesk.example/#/activate?token=opaque-secret', '#/activate?token=opaque-secret']:
            with self.subTest(link=link):
                self.write('Activate: ' + link)
                self.assertEqual(captured_invite({}, 'own@example.test', after=0), 'opaque-secret')

    def test_otp_uses_matching_recipient_and_message_purpose(self):
        self.write('Code: 654321', purpose='password_reset', name='a-own.json')
        self.write('Code: 111111', purpose='password_change', name='z-wrong-purpose.json')
        self.write('Code: 222222', purpose='password_reset', recipient='other@example.test', name='zz-other.json')
        self.assertEqual(captured_otp('own@example.test', after=0, purpose='password_reset'), '654321')

    def test_non_test_environment_and_non_synthetic_address_are_rejected(self):
        with patch.dict(os.environ, {'ENV': 'production'}):
            with self.assertRaises(AssertionError):
                captured_otp('own@example.test', after=0, purpose='password_reset')
        with self.assertRaises(AssertionError):
            captured_otp('person@gmail.com', after=0, purpose='password_reset')


if __name__ == '__main__':
    unittest.main()
