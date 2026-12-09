"""Read mounted SMTP credentials without exposing values in error messages."""
import os
from pathlib import Path
import stat


def read_smtp_password(path: Path) -> str:
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, 'r', encoding='utf-8') as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
            raise ValueError('SMTP secret must be a small regular file')
        if os.name != 'nt' and (info.st_mode & 0o077 or info.st_uid not in (os.getuid(), 0)):
            raise ValueError('SMTP secret permissions are unsafe')
        value = source.read().strip()
        if not value or '\n' in value or '\r' in value:
            raise ValueError('SMTP secret is empty or invalid')
        return value
