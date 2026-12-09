"""Manually armed, staging-only Gmail UAT. Never prints mail or secrets."""
import argparse
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
import json
import os
from pathlib import Path
import smtplib
import ssl
import stat
import time

SENDER = 'riskdesksupport@gmail.com'
ROOT = Path('/app/storage/mail')
SECRET = Path('/run/secrets/gmail-uat.json')
BUDGET = 3
TTL = 600


class PolicyError(Exception):
    """A deliberately non-sensitive operator error."""


def validate_secret_permissions(info):
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 10001 or info.st_mode & 0o077:
        raise PolicyError('Secret must be a private regular file owned by UID 10001')


class Gateway:
    def __init__(self, root=ROOT, config=SECRET, now=time.time):
        self.root = Path(root)
        self.config = Path(config)
        self.now = now
        self.path = self.root / '.gmail-uat-session.json'

    @contextmanager
    def _locked(self):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        lockpath = self.root / '.gmail-uat-session.lock'
        fd = os.open(lockpath, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        with os.fdopen(fd, 'r+b') as handle:
            if os.name == 'nt':
                import msvcrt
                if os.fstat(handle.fileno()).st_size == 0:
                    handle.write(b'0')
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if os.name == 'nt':
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle, fcntl.LOCK_UN)

    def _read(self):
        if not self.path.exists():
            return dict(active=False, attempts=0, expires_at=0, session=False, enforced=False)
        try:
            value = json.loads(self.path.read_text(encoding='utf-8'))
            if (set(value) != {'active', 'attempts', 'expires_at', 'session', 'enforced'}
                    or type(value['attempts']) is not int or not 0 <= value['attempts'] <= BUDGET
                    or type(value['expires_at']) not in (int, float)
                    or not all(type(value[key]) is bool for key in ('active', 'session', 'enforced'))):
                raise ValueError()
            return value
        except (OSError, ValueError, TypeError):
            raise PolicyError('Session policy is invalid; operator investigation required') from None

    def _write(self, value):
        temporary = self.path.with_suffix('.tmp')
        fd = os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            os.chmod(temporary, 0o600)
            json.dump(value, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, self.path)
        if os.name != 'nt':
            directory = os.open(self.root, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)

    def _config(self):
        if os.environ.get('ENV') != 'staging':
            raise PolicyError('Gateway requires ENV=staging')
        try:
            # Refuse symlinks before opening; fstat validates the opened file too.
            validate_secret_permissions(self.config.lstat())
            fd = os.open(self.config, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
            with os.fdopen(fd, encoding='utf-8') as handle:
                validate_secret_permissions(os.fstat(handle.fileno()))
                value = json.load(handle)
            recipient = value.get('recipient', '')
            if (value.get('username') != SENDER or not isinstance(value.get('password'), str)
                    or not value['password'].strip() or not isinstance(recipient, str)
                    or '\r' in recipient or '\n' in recipient or parseaddr(recipient)[1] != recipient
                    or recipient.count('@') != 1 or any(c.isspace() for c in recipient)):
                raise ValueError()
            return value
        except (OSError, ValueError, TypeError, AttributeError):
            raise PolicyError('Gmail UAT secret is missing or invalid') from None

    def _active(self, value):
        return value['active'] and value['attempts'] < BUDGET and self.now() < value['expires_at']

    def boot(self):
        """Call once before accepting SMTP: every service start returns to capture."""
        with self._locked():
            value = self._read()
            value.update(active=False, enforced=False)
            self._write(value)

    def enable(self, new_session=False):
        self._config()
        with self._locked():
            value = self._read()
            if self._active(value):
                raise PolicyError('Disable the current session before creating another')
            if value['session'] and not new_session:
                raise PolicyError('Explicit --new-session required to renew a prior session')
            self._write(dict(active=True, attempts=0, expires_at=self.now() + TTL, session=True, enforced=True))

    def disable(self):
        with self._locked():
            value = self._read()
            value.update(active=False, enforced=False)
            self._write(value)

    def status(self):
        with self._locked():
            value = self._read()
            return dict(active=self._active(value), attempts=value['attempts'], budget=BUDGET, expires_at=value['expires_at'])

    def forward(self, recipients, data):
        """None means captured/forwarded; a generic SMTP 451 means no success."""
        try:
            with self._locked():
                value = self._read()
                if not value['enforced']:
                    return None
                config = self._config()
                message = BytesParser(policy=policy.SMTP).parsebytes(data)
                purposes = message.get_all('X-RiskDesk-Purpose', [])
                if recipients != [config['recipient']] or len(purposes) != 1 or purposes[0] not in ('password_reset', 'password_change'):
                    return None
                if not self._active(value):
                    return '451 Supervised staging session is inactive'
                # Durable reservation precedes any network activity. Never refunded.
                value['attempts'] += 1
                if value['attempts'] == BUDGET:
                    value['active'] = False
                self._write(value)
            self._deliver(config, recipients, message)
            return None
        except Exception:
            # Never expose SMTP errors, credentials, addresses, or message contents.
            return '451 Supervised staging delivery failed'


    def _deliver(self, config, recipients, message):
        for name in ('From', 'Sender', 'Return-Path', 'Reply-To', 'To', 'Cc', 'Bcc'):
            if name in message:
                del message[name]
        message['From'] = 'RiskDesk <' + SENDER + '>'
        message['To'] = recipients[0]
        with smtplib.SMTP('smtp.gmail.com', 587, timeout=20) as client:
            client.ehlo()
            client.starttls(context=ssl.create_default_context())
            client.ehlo()
            client.login(SENDER, config['password'])
            if client.sendmail(SENDER, recipients, message.as_bytes()):
                raise PolicyError('Delivery refused')


def create_gateway(root=ROOT):
    mode = os.environ.get('STAGING_MAIL_MODE', 'capture')
    if mode == 'members_otp':
        from member_mail import MemberGateway
        return MemberGateway(root)
    if mode != 'capture':
        raise PolicyError('Unknown staging mail mode')
    return Gateway(root)


def main():
    parser = argparse.ArgumentParser(description='Supervised staging UAT: 10 minutes, at most 3 attempts')
    parser.add_argument('command', choices=('enable', 'status', 'disable'))
    parser.add_argument('--new-session', action='store_true')
    args = parser.parse_args()
    try:
        gateway = create_gateway()
        if args.command == 'enable':
            gateway.enable(new_session=args.new_session)
        elif args.command == 'disable':
            gateway.disable()
        print(json.dumps(gateway.status()))
    except (PolicyError, OSError):
        parser.exit(1, 'Gmail UAT command refused; check private configuration and session policy\n')


if __name__ == '__main__':
    main()
