"""Private disposable-test mailbox reader. Never use for production mailboxes."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import json
import os
import re
from email import policy
from email.parser import Parser
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit

def captured_mail(email, *, after=0, purpose=None):
    """Read only this disposable fixture's synthetic recipient; never log secrets."""
    assert os.environ.get("ENV") == "test"
    assert email.endswith("@example.test")
    root = Path(os.environ["MAIL_CAPTURE_ROOT"])
    deadline = monotonic() + 15
    while monotonic() < deadline:
        for path in sorted(root.glob("*.json"), reverse=True):
            if path.name.startswith(".") or path.stat().st_mtime < after:
                continue
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if email not in record.get("recipients", []):
                continue
            message = Parser(policy=policy.default).parsestr(record["message"])
            if purpose is not None and message.get("X-RiskDesk-Purpose") != purpose:
                continue
            body = message.get_body(preferencelist=("plain",))
            return body.get_content() if body else message.get_content()
        sleep(0.1)
    raise AssertionError("Expected synthetic verification email was not captured")


def captured_invite(body, email, *, after):
    if body.get("invite_token"):
        return body["invite_token"]
    text_body = captured_mail(email, after=after)
    links = re.findall(r"(?:https?://[^\s]+|#/activate\?[^\s]+)", text_body)
    for link in links:
        # Invitation links keep their existing activation behavior.
        query = urlsplit(link).query or urlsplit(urlsplit(link).fragment).query
        token = parse_qs(query).get("token")
        if token:
            return token[0]
    raise AssertionError("Captured synthetic invitation did not contain its activation link")


def captured_otp(email, *, after, purpose):
    text_body = captured_mail(email, after=after, purpose=purpose)
    matches = re.findall(r"(?<![0-9])[0-9]{6}(?![0-9])", text_body)
    assert len(matches) == 1, "Expected one verification code in synthetic email"
    return matches[0]

