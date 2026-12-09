import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException
from app.modules.admin import service as module


class AdminRecoveryTests(unittest.TestCase):
    def service(self):
        service = object.__new__(module.AdminService)
        service.session = Mock()
        service.session.get.return_value = SimpleNamespace(id=7, email='member@example.test', full_name='Member', is_active=True, password_set_at=datetime.now(timezone.utc))
        service.settings = SimpleNamespace(password_reset_token_expire_minutes=30)
        service.actor_id = 1
        service._lock = Mock()
        service._record = Mock()
        return service

    def test_admin_sends_guidance_without_issuing_reset_credential(self):
        service = self.service()
        with patch.object(module, 'issue_account_token') as issue, patch.object(module, 'send_password_recovery_guidance', return_value=True), patch.object(module, 'invalidate_user_tokens') as invalidate:
            response = service.issue_reset_link(7)
        issue.assert_not_called()
        invalidate.assert_called_once()
        self.assertIsNone(response.reset_token)
        self.assertEqual(response.delivery, 'email')

    def test_delivery_failure_does_not_report_success_or_manual_credential(self):
        service = self.service()
        with patch.object(module, 'send_password_recovery_guidance', return_value=False), patch.object(module, 'invalidate_user_tokens'):
            with self.assertRaises(HTTPException) as error:
                service.issue_reset_link(7)
        self.assertEqual(error.exception.status_code, 503)


if __name__ == '__main__':
    unittest.main()
