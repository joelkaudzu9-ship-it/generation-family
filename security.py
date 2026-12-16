import time
from collections import defaultdict, deque

from werkzeug.security import generate_password_hash, check_password_hash


def hash_password(password):
    return generate_password_hash(password)


def verify_password(stored, given):
    """Return (ok, needs_rehash). Accepts old plain-text passwords so they can be upgraded at login."""
    if not stored or not given:
        return False, False
    if stored.startswith(('pbkdf2:', 'scrypt:')):
        return check_password_hash(stored, given), False
    ok = stored.encode() == given.encode()
    return ok, ok


# Simple per-process rate limiter (each gunicorn worker keeps its own count)
_hits = defaultdict(deque)


def too_many(key, limit, seconds):
    now = time.monotonic()
    hits = _hits[key]
    while hits and now - hits[0] > seconds:
        hits.popleft()
    if len(hits) >= limit:
        return True
    hits.append(now)
    return False
