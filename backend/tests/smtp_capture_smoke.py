"""Disposable runner gate: synthetic mail only; never prints message contents."""
from email.message import EmailMessage
import errno
import json
import os
from pathlib import Path
import smtplib
import stat
import time
from uuid import uuid4


def main():
    if os.environ.get('ENV') != 'test':
        raise SystemExit('SMTP capture smoke requires ENV=test')
    root = Path(os.environ['MAIL_CAPTURE_ROOT'])
    if root != Path('/tmp/riskdesk-mail') or root.is_symlink():
        raise SystemExit('Unexpected CI capture directory')
    probe = root / ('.readonly-probe-' + uuid4().hex)
    try:
        with probe.open('x'):
            pass
    except OSError as error:
        if error.errno not in (errno.EROFS, errno.EACCES, errno.EPERM):
            raise
    else:
        probe.unlink()
        raise SystemExit('Runner capture mount must be read-only')
    recipient = 'smtp-smoke-' + uuid4().hex + '@example.test'
    message = EmailMessage()
    message['From'] = 'RiskDesk <riskdesksupport@gmail.com>'
    message['To'] = recipient
    message['Subject'] = 'Disposable capture readiness'
    message.set_content('Synthetic capture readiness check')
    with smtplib.SMTP('smtp', 1025, timeout=5) as client:
        client.send_message(message)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        for path in root.glob('*.json'):
            if path.name.startswith('.'):
                continue
            record = json.loads(path.read_text(encoding='utf-8'))
            if record['recipients'] == [recipient]:
                info = path.stat()
                assert info.st_uid == 10001 and stat.S_IMODE(info.st_mode) == 0o600
                assert 'Synthetic capture readiness check' in record['message']
                policy = json.loads((root / '.gmail-uat-session.json').read_text(encoding='utf-8'))
                assert policy['active'] is False and policy['attempts'] == 0
                print('CI SMTP capture passed: private mail, read-only runner, no forwarding')
                return
        time.sleep(0.05)
    raise SystemExit('Synthetic SMTP message was not captured')


if __name__ == '__main__':
    main()
