"""An optional link on an event (a meeting link, a sign-up form, a map).

The events table has no column for it, and tables cannot be changed from here, so the link
is kept at the end of the description as  [[link:Button text|https://...]]  and is separated
out again wherever events are read. Saving can never fail because of a missing column.
"""
import re

_MARK = re.compile(r'\s*\[\[link:([^|\]]*)\|([^\]]+)\]\]\s*$')
DEFAULT_LABEL = 'Join or register'


def clean_url(value):
    """A safe address, or '' if there is none. Raises ValueError for anything that is not a web or email link."""
    value = (value or '').strip()
    if not value:
        return ''
    if not re.match(r'^[a-z][a-z0-9+.-]*:', value, re.I):
        value = 'https://' + value
    if not re.match(r'^(https?://[^\s]+\.[^\s]+|mailto:[^\s@]+@[^\s@]+)$', value, re.I) or any(c in value for c in '"<>|]'):
        raise ValueError('Please enter a full web link such as https://zoom.us/j/123456')
    return value


def split(description):
    """(text, label, url) from a stored description."""
    description = description or ''
    found = _MARK.search(description)
    if not found:
        return description, '', ''
    return description[:found.start()].rstrip(), found.group(1).strip(), found.group(2).strip()


def join(text, label, url):
    """A description to store, with the link added at the end."""
    text = (text or '').strip()
    if not url:
        return text
    label = re.sub(r'[|\[\]\r\n]', ' ', (label or '').strip())[:60].strip()
    return f'{text}\n\n[[link:{label}|{url}]]'.strip()


def with_link(event):
    """The event with description cleaned and link_url / link_label added."""
    text, label, url = split(event.get('description'))
    return dict(event, description=text, link_label=label or DEFAULT_LABEL, link_url=url)
