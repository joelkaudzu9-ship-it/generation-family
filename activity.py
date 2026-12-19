"""A record of what admins do: who added, changed or deleted what, and when.

Writing the record is best effort: if the table is missing or the database is slow, the admin's
own action still goes through and nothing is shown to them. Passwords and message text are never recorded;
only a title or name, so the log says "Deleted blog post" or "Saved sermon: Walking in Revival".
"""
import re
import time
import logging
from flask import request, session
from supabase_client import supabase_insert

log = logging.getLogger(__name__)

NOUNS = {
    'blog': 'blog post', 'news': 'news post', 'sermons': 'sermon', 'events': 'event', 'leadership': 'leader',
    'leadership-pages': 'leadership page', 'ministries': 'ministry', 'testimonials': 'testimony', 'creatives': 'creative',
    'media': 'media item', 'marketplace': 'marketplace item', 'retreats': 'retreat', 'hero': 'home slide',
    'section-images': 'page banner', 'story-sections': 'story section', 'settings': 'site settings', 'users': 'admin user',
    'newsletter': 'newsletter', 'family-groups': 'family group', 'messages': 'message', 'prayer-rhythms': 'prayer rhythm',
    'giving': 'giving method', 'books': 'book',
}
VERBS = {'delete': 'Deleted', 'publish': 'Published', 'approve': 'Approved', 'reject': 'Rejected', 'reply': 'Replied to',
         'send': 'Sent', 'edit': 'Edited', 'add': 'Added', 'toggle': 'Changed', 'mark-read': 'Marked read',
         'reset-password': 'Reset the password of', 'archive': 'Archived'}
TITLE_FIELDS = ('title', 'name', 'display_name', 'username', 'subject', 'method', 'slug')
SKIP = ('login', 'logout', 'activity', 'email-test')

_missing_until = 0  # when the table is missing, stop trying for a while


def describe(path, form):
    """(action, target) for a change made at this admin address, or None if it is not worth recording."""
    parts = [p for p in path.split('/') if p][1:]  # drop 'admin'
    if not parts or parts[0] in SKIP:
        return None
    area = parts[0]
    noun = NOUNS.get(area) or area.replace('-', ' ')
    if area == 'blog' and form.get('kind') == 'news':
        noun = 'news post'
    verb = None
    for part in reversed(parts[1:]):
        if part in VERBS:
            verb = VERBS[part]
            break
    if verb is None:
        extra = [p for p in parts[1:] if not p.isdigit()]
        verb = (extra[-1].replace('-', ' ').capitalize() + ' —') if extra else 'Saved'
    target = next((form.get(f).strip()[:80] for f in TITLE_FIELDS if form.get(f) and form.get(f).strip()), '')
    if not target:
        number = next((p for p in parts if p.isdigit()), '')
        target = f'#{number}' if number else ''
    return f'{verb} {noun}', target


def record(action, target=''):
    global _missing_until
    if time.time() < _missing_until:
        return
    user = session.get('admin_user') or {}
    try:
        supabase_insert('activity_log', {'admin_name': user.get('display_name') or user.get('username') or 'Unknown',
                                         'action': action[:120], 'target': target[:160]})
    except Exception as error:  # a missing table or a slow database must never block the admin's work
        _missing_until = time.time() + 600
        log.warning('Activity not recorded: %s', error)


def attach(blueprint):
    @blueprint.after_request
    def remember_change(response):
        try:
            if request.method == 'POST' and response.status_code in (200, 302, 303):
                if request.path.rstrip('/') == '/admin/login' and session.get('admin_user'):
                    record('Signed in')
                else:
                    found = describe(request.path, request.form)
                    if found:
                        record(*found)
        except Exception as error:
            log.warning('Activity not recorded: %s', error)
        return response
