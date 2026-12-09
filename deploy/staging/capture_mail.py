"""Private staging SMTP sink with manually supervised Gmail UAT."""
import asyncore
import json
import os
from pathlib import Path
import smtpd
from datetime import datetime, timezone
from gmail_uat import create_gateway

ROOT = Path(os.environ.get('MAIL_CAPTURE_ROOT', '/app/storage/mail'))
GATEWAY = create_gateway(ROOT)


class Capture(smtpd.SMTPServer):
    def process_message(self, peer, mailfrom, rcpttos, data, **kwargs):
        # Real member OTPs are delivered without retaining plaintext copies.
        if hasattr(GATEWAY, 'should_capture') and not GATEWAY.should_capture(rcpttos, data):
            return GATEWAY.forward(rcpttos, data)
        files = [path for path in ROOT.glob('*.json') if not path.name.startswith('.')]
        if len(files) >= 100:
            return '452 Staging mailbox is full'
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')
        path = ROOT / (stamp + '.json')
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump({'sender': mailfrom, 'recipients': rcpttos, 'message': data.decode('utf-8', errors='replace')}, handle)
        return GATEWAY.forward(rcpttos, data)


if __name__ == '__main__':
    GATEWAY.boot()
    Capture(('0.0.0.0', 1025), None, data_size_limit=2_000_000, decode_data=False)
    asyncore.loop()
