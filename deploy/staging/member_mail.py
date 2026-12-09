"""Persistent Staging OTP delivery; credentials and mail bodies never enter logs."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import hashlib
import hmac
import json
import os
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr

from gmail_uat import Gateway, PolicyError


class MemberGateway(Gateway):
    DAILY_LIMIT = 200
    HOURLY_LIMIT = 40
    RECIPIENT_DAILY_LIMIT = 10
    RECIPIENT_HOURLY_LIMIT = 5

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.path = self.root / '.gmail-members-policy.json'

    def _read(self):
        now = int(self.now())
        value = dict(day=now // 86400, hour=now // 3600, daily=0, hourly=0,
                     delivered=0, last_success=0, recipients={})
        if self.path.exists():
            try:
                saved = json.loads(self.path.read_text(encoding='utf-8'))
                assert set(saved) == set(value)
                assert all(type(saved[key]) is int and saved[key] >= 0
                           for key in value if key != 'recipients')
                assert isinstance(saved['recipients'], dict) and len(saved['recipients']) <= self.DAILY_LIMIT
                for key, counters in saved['recipients'].items():
                    assert len(key) == 64 and all(c in '0123456789abcdef' for c in key)
                    assert set(counters) == {'daily', 'hour', 'hourly'}
                    assert all(type(n) is int and n >= 0 for n in counters.values())
                value = saved
            except (OSError, ValueError, TypeError, AssertionError, AttributeError):
                raise PolicyError('Member delivery policy invalid') from None
        if value['day'] != now // 86400:
            value.update(day=now // 86400, daily=0, delivered=0, recipients={})
        if value['hour'] != now // 3600:
            value.update(hour=now // 3600, hourly=0)
        return value

    @staticmethod
    def _message(data):
        return BytesParser(policy=policy.SMTP).parsebytes(data)

    def should_capture(self, recipients, data):
        purposes = self._message(data).get_all('X-RiskDesk-Purpose', [])
        if not any(p in ('password_reset', 'password_change') for p in purposes):
            return True
        if len(recipients) != 1:
            return False
        domain = recipients[0].rpartition('@')[2].lower()
        return (domain in {'example.com', 'example.org', 'example.net', 'localhost'}
                or domain.endswith(('.test', '.invalid', '.localhost', '.example')))

    def boot(self):
        self._config()  # Requires staging and the existing private sender secret.
        with self._locked():
            self._write(self._read())  # Keep budgets; never reset on restart.

    def enable(self, new_session=False):
        raise PolicyError('Persistent member delivery is configured on the SMTP service')

    def disable(self):
        raise PolicyError('Set STAGING_MAIL_MODE=capture and recreate SMTP to disable member delivery')

    def status(self):
        self._config()
        with self._locked():
            state = self._read()
            return dict(mode='members_otp', active=True, daily_attempts=state['daily'],
                        daily_budget=self.DAILY_LIMIT, hourly_attempts=state['hourly'],
                        hourly_budget=self.HOURLY_LIMIT, delivered=state['delivered'],
                        last_success=state['last_success'])

    def forward(self, recipients, data):
        try:
            config = self._config()
            if self.should_capture(recipients, data):
                return None
            message = self._message(data)
            purposes = message.get_all('X-RiskDesk-Purpose', [])
            if (len(recipients) != 1 or len(purposes) != 1
                    or purposes[0] not in ('password_reset', 'password_change')):
                raise PolicyError('Single OTP recipient required')
            recipient = recipients[0]
            if (not isinstance(recipient, str) or len(recipient) > 320 or recipient.count('@') != 1
                    or parseaddr(recipient)[1] != recipient
                    or any(c.isspace() or ord(c) < 33 or ord(c) > 126 for c in recipient)):
                raise PolicyError('Invalid recipient')
            identifier = hmac.new(config['password'].encode(), b'RiskDesk staging mail budget\0' + recipient.casefold().encode(), hashlib.sha256).hexdigest()
            with self._locked():
                state = self._read()
                counter = state['recipients'].get(identifier, dict(daily=0, hour=state['hour'], hourly=0))
                if counter['hour'] != state['hour']:
                    counter.update(hour=state['hour'], hourly=0)
                if (state['daily'] >= self.DAILY_LIMIT or state['hourly'] >= self.HOURLY_LIMIT
                        or counter['daily'] >= self.RECIPIENT_DAILY_LIMIT
                        or counter['hourly'] >= self.RECIPIENT_HOURLY_LIMIT):
                    return '451 OTP delivery temporarily limited'
                state['daily'] += 1
                state['hourly'] += 1
                counter['daily'] += 1
                counter['hourly'] += 1
                state['recipients'][identifier] = counter
                self._write(state)  # Reserve before network; ambiguous failures are not refunded.
            self._deliver(config, recipients, message)
            with self._locked():
                state = self._read()
                state['delivered'] += 1
                state['last_success'] = int(self.now())
                self._write(state)
            return None
        except Exception:
            return '451 OTP delivery temporarily unavailable'
