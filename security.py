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


# ---------- Password reset tokens (no database table needed) ----------
import time
import threading
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

RESET_MAX_AGE = 60 * 60  # links work for one hour


def _serializer(secret_key):
    return URLSafeTimedSerializer(secret_key, salt='member-password-reset')


def make_reset_token(secret_key, member):
    """Token tied to the member's current password hash, so it stops working once used."""
    return _serializer(secret_key).dumps({'id': member['id'], 'fp': (member.get('password') or '')[-12:]})


def read_reset_token(secret_key, token):
    """Return the token payload, or None if it is invalid or expired."""
    try:
        return _serializer(secret_key).loads(token, max_age=RESET_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None


# ---------- Simple per-process rate limiter ----------
_hits = {}
_lock = threading.Lock()


def too_many_attempts(key, limit=8, window=600):
    """Record an attempt for `key`; return True once it has been used more than `limit` times in `window` seconds."""
    now = time.time()
    with _lock:
        recent = [t for t in _hits.get(key, []) if now - t < window]
        recent.append(now)
        _hits[key] = recent
        if len(_hits) > 5000:  # keep memory small
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > window]:
                _hits.pop(k, None)
        return len(recent) > limit
