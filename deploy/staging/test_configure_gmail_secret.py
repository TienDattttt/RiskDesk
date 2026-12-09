import json
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import configure_gmail_secret as entry


class SecretEntryTests(unittest.TestCase):
    def test_password_spaces_and_invalid_inputs(self):
        self.assertEqual(entry.validate_password('abcd efgh ijkl mnop'), 'abcdefghijklmnop')
        for value in ['', 'short', 'a' * 17, 'é' * 16, 'a' * 15 + '\t', 'a' * 15 + '\n']:
            with self.assertRaises(entry.ConfigurationError):
                entry.validate_password(value)

    def test_recipient_validation(self):
        self.assertEqual(entry.validate_recipient('approved@example.org'), 'approved@example.org')
        for value in ['', 'invalid', 'Name <approved@example.org>', 'a@b\r\nBcc:c@d', 'a b@example.org']:
            with self.assertRaises(entry.ConfigurationError):
                entry.validate_recipient(value)

    def test_atomic_save_private_file_and_existing_recipient(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            with patch.object(entry.os, 'chown', create=True) as chown:
                entry.save_secret(base, 'abcdefghijklmnop', 'approved@example.org')
            path = base / '.secrets' / 'gmail-uat.json'
            saved = json.loads(path.read_text())
            self.assertEqual(saved, {'username': 'riskdesksupport@gmail.com', 'password': 'abcdefghijklmnop', 'recipient': 'approved@example.org'})
            self.assertEqual(entry.existing_recipient(base), 'approved@example.org')
            self.assertIn(unittest.mock.call(path.parent, 0, 0), chown.call_args_list)
            self.assertTrue(any(call.args[1:] == (10001, 10001) for call in chown.call_args_list))
            if os.name != 'nt':
                self.assertEqual(path.stat().st_mode & 0o777, 0o400)
                self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ['gmail-uat.json'])

    def test_reject_symlink_without_overwriting_target(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            directory = base / '.secrets'
            directory.mkdir()
            target = base / 'target'
            target.write_text('unchanged')
            try:
                (directory / 'gmail-uat.json').symlink_to(target)
            except OSError:
                self.skipTest('OS does not permit symlink creation')
            with self.assertRaises(entry.ConfigurationError):
                entry.save_secret(base, 'abcdefghijklmnop', 'approved@example.org')
            self.assertEqual(target.read_text(), 'unchanged')

    def test_failed_replace_preserves_previous_secret_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            directory = base / '.secrets'
            directory.mkdir()
            path = directory / 'gmail-uat.json'
            path.write_text('previous')
            with patch.object(entry.os, 'chown', create=True), patch.object(entry.os, 'replace', side_effect=OSError('failure')):
                with self.assertRaises(OSError):
                    entry.save_secret(base, 'abcdefghijklmnop', 'approved@example.org')
            self.assertEqual(path.read_text(), 'previous')
            self.assertEqual(sorted(p.name for p in directory.iterdir()), ['gmail-uat.json'])

    def test_main_refuses_noninteractive_or_nonroot_before_prompting(self):
        for uid, tty in [(10001, True), (0, False)]:
            with patch.object(entry.os, 'geteuid', return_value=uid, create=True), patch.object(entry.sys.stdin, 'isatty', return_value=tty), patch.object(entry.sys.stdout, 'isatty', return_value=tty), patch.object(entry.sys, 'stderr', new=io.StringIO()), patch.object(entry.getpass, 'getpass') as prompt:
                self.assertEqual(entry.main(), 1)
                prompt.assert_not_called()

    def test_getpass_echo_warning_aborts_before_save(self):
        import warnings
        def echo_warning(*args):
            warnings.warn('echo fallback forbidden', entry.getpass.GetPassWarning)
            return 'abcdefghijklmnop'
        with patch.object(entry.os, 'geteuid', return_value=0, create=True), patch.object(entry.sys.stdin, 'isatty', return_value=True), patch.object(entry.sys.stdout, 'isatty', return_value=True), patch.object(entry.sys, 'stderr', new=io.StringIO()), patch.object(entry, 'existing_recipient', return_value='approved@example.org'), patch.object(entry.getpass, 'getpass', side_effect=echo_warning), patch.object(entry, 'save_secret') as save:
            self.assertEqual(entry.main(), 1)
            save.assert_not_called()


if __name__ == '__main__':
    unittest.main()
