"""Private staging SMTP sink. Never forwards mail or exposes reset tokens over HTTP."""
import asyncore
import json
from pathlib import Path
import smtpd
from datetime import datetime, timezone

ROOT = Path('/app/storage/mail')


class Capture(smtpd.SMTPServer):
    def process_message(self, peer, mailfrom, rcpttos, data, **kwargs):
        files = sorted(ROOT.glob('*.json'))
        if len(files) >= 100:
            return '452 Staging mailbox is full'
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')
        path = ROOT / (stamp + '.json')
        path.write_text(json.dumps({'sender': mailfrom, 'recipients': rcpttos, 'message': data.decode('utf-8', errors='replace')}), encoding='utf-8')
        path.chmod(0o600)


Capture(('0.0.0.0', 1025), None, data_size_limit=2_000_000, decode_data=False)
asyncore.loop()
