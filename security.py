import time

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


MAX_ATTEMPTS = 5
WINDOW = 15 * 60
_failures = {}  # per server process; resets on restart


def login_blocked(key):
    recent = [t for t in _failures.get(key, []) if time.time() - t < WINDOW]
    _failures[key] = recent
    return len(recent) >= MAX_ATTEMPTS


def record_failure(key):
    _failures.setdefault(key, []).append(time.time())


def clear_failures(key):
    _failures.pop(key, None)
