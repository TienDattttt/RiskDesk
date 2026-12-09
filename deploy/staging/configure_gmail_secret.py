"""Interactive, host-only Gmail secret entry. Does not operate any service."""
from email.utils import parseaddr
import getpass
import hmac
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import warnings

BASE = Path('/home/ubuntu/riskdesk-staging-20261208/deploy/staging')
SENDER = 'riskdesksupport@gmail.com'


class ConfigurationError(Exception):
    pass


def validate_password(value):
    value = value.replace(' ', '')
    if len(value) != 16 or any(not 33 <= ord(character) <= 126 for character in value):
        raise ConfigurationError('App Password must contain 16 ASCII characters after removing spaces')
    return value


def validate_recipient(value):
    if (not isinstance(value, str) or value.count('@') != 1 or parseaddr(value)[1] != value
            or any(character.isspace() or ord(character) < 33 or ord(character) > 126 for character in value)
            or not all(value.split('@'))):
        raise ConfigurationError('Approved recipient is invalid')
    return value


def _check_path(path):
    # Check every component rather than resolving away a symlink.
    for component in (path, *path.parents):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise ConfigurationError('Symlink paths are refused')
    if path.exists() and not path.is_file():
        raise ConfigurationError('Secret target must be a regular file')


def existing_recipient(base=BASE):
    path = Path(base) / '.secrets' / 'gmail-uat.json'
    _check_path(path)
    if not path.exists():
        return None
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(fd, encoding='utf-8') as handle:
            value = json.load(handle)
        recipient = value.get('recipient')
        return validate_recipient(recipient) if recipient else None
    except (ValueError, TypeError, AttributeError):
        raise ConfigurationError('Existing secret configuration is invalid') from None


def save_secret(base, password, recipient):
    password = validate_password(password)
    recipient = validate_recipient(recipient)
    directory = Path(base) / '.secrets'
    path = directory / 'gmail-uat.json'
    _check_path(path)
    directory.mkdir(mode=0o700, exist_ok=True)
    os.chown(directory, 0, 0)
    os.chmod(directory, 0o700)
    temporary = None
    try:
        fd, filename = tempfile.mkstemp(prefix='.gmail-uat-', dir=directory)
        temporary = Path(filename)
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(dict(username=SENDER, password=password, recipient=recipient), handle)
            handle.flush()
            os.chown(temporary, 10001, 10001)
            os.chmod(temporary, 0o400)
            os.fsync(handle.fileno())
        _check_path(path)
        os.replace(temporary, path)
        temporary = None
        if os.name != 'nt':
            directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if temporary is not None:
            # Windows also needs this when tests exercise a failed replacement.
            temporary.chmod(0o600)
            temporary.unlink()


def main():
    if (not hasattr(os, 'geteuid') or os.geteuid() != 0
            or not sys.stdin.isatty() or not sys.stdout.isatty()):
        print('Requires sudo and an interactive terminal.', file=sys.stderr)
        return 1
    try:
        recipient = existing_recipient()
        if recipient is None:
            recipient = validate_recipient(input('Approved recipient: ').strip())
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            password = validate_password(getpass.getpass('Gmail App Password: '))
            confirmation = validate_password(getpass.getpass('Confirm App Password: '))
        if not hmac.compare_digest(password, confirmation):
            raise ConfigurationError('App Password confirmation did not match')
        save_secret(BASE, password, recipient)
        print('Private secret saved. Capture remains the default; this script never arms delivery.')
        print('Operator must recreate only the SMTP service to refresh the bind mount before arming UAT.')
        return 0
    except (ConfigurationError, OSError, ValueError, getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        # Never format an exception: upstream or parser text could contain values.
        print('Secret entry refused or interrupted; check configuration and retry interactively.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
