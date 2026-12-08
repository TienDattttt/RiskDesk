"""Staging-only admission control to protect the shared SQL engine during small tests."""
import asyncio
from collections import deque
from time import monotonic

from app.main import app as application

semaphore = asyncio.Semaphore(1)
recent = deque()
pending = 0


async def app(scope, receive, send):
    global pending
    if scope['type'] != 'http':
        return await application(scope, receive, send)
    now = monotonic()
    while recent and recent[0] < now - 60:
        recent.popleft()
    if pending >= 24 or len(recent) >= 120:
        await send({'type': 'http.response.start', 'status': 429, 'headers': [(b'content-type', b'application/json'), (b'retry-after', b'5')]})
        await send({'type': 'http.response.body', 'body': b'{"detail":"Staging capacity is limited; retry shortly"}'})
        return
    recent.append(now)
    pending += 1
    try:
        async with semaphore:
            return await application(scope, receive, send)
    finally:
        pending -= 1
