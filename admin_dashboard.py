"""Numbers and navigation for the admin area."""
from datetime import datetime, timedelta, timezone

from supabase_client import supabase_get

# (group heading, [(label, path, icon, roles)])
NAV = [
    ('People', [
        ('Messages', '/admin/messages', 'fa-inbox', ('admin',)),
        ('Family Groups', '/admin/family-groups', 'fa-people-roof', ('admin',)),
        ('Newsletter', '/admin/newsletter', 'fa-paper-plane', ('admin',)),
        ('Users', '/admin/users', 'fa-user-shield', ('admin',)),
        ('Activity', '/admin/activity', 'fa-clock-rotate-left', ('admin',)),
    ]),
    ('Content', [
        ('Sermons', '/admin/sermons', 'fa-microphone-lines', ('admin', 'sermons')),
        ('Events', '/admin/events', 'fa-calendar-days', ('admin', 'events')),
        ('News', '/admin/news', 'fa-bullhorn', ('admin', 'blog')),
        ('Blog', '/admin/blog', 'fa-pen-nib', ('admin', 'blog')),
        ('Testimonials', '/admin/testimonials', 'fa-quote-left', ('admin', 'testimonials')),
        ('Ministries', '/admin/ministries', 'fa-church', ('admin', 'ministries')),
        ('Leadership', '/admin/leadership', 'fa-user-tie', ('admin', 'leadership')),
        ('Leadership Pages', '/admin/leadership-pages', 'fa-sitemap', ('admin', 'leadership')),
        ('Creatives', '/admin/creatives', 'fa-palette', ('admin', 'creatives')),
        ('Media', '/admin/media', 'fa-photo-film', ('admin', 'media')),
        ('Marketplace', '/admin/marketplace', 'fa-store', ('admin',)),
        ('Retreats', '/admin/retreats', 'fa-mountain-sun', ('admin',)),
    ]),
    ('Website', [
        ('Hero Images', '/admin/hero', 'fa-images', ('admin',)),
        ('Page Banners', '/admin/section-images', 'fa-panorama', ('admin',)),
        ('Our Story', '/admin/story-sections', 'fa-book-open', ('admin',)),
        ('Prayer Rhythms', '/admin/prayer-rhythms', 'fa-hands-praying', ('admin',)),
        ('Giving', '/admin/giving-info', 'fa-hand-holding-heart', ('admin',)),
        ('FAQs', '/admin/faqs-manage', 'fa-circle-question', ('admin',)),
        ('Settings', '/admin/settings', 'fa-gear', ('admin',)),
    ]),
]


def nav_for(roles, user_id=None):
    groups = []
    for heading, items in NAV:
        allowed = [i for i in items if 'admin' in roles or set(i[3]) & set(roles)]
        if allowed:
            groups.append((heading, allowed))
    if user_id and 'admin' not in roles:
        try:
            assigned = supabase_get('family_groups', {'leader_user_id': f'eq.{user_id}', 'order': 'name.asc'}) or []
        except Exception:
            assigned = []
        if assigned:
            groups.append(('My groups', [
                (group.get('name') or 'My Family Group',
                 f"/admin/family-groups/{group.get('id')}/manage", 'fa-people-group', ('group_leader',))
                for group in assigned
            ]))
    return groups


def _rows(table, params=None):
    """A failed or missing table shows as unknown instead of breaking the dashboard."""
    try:
        return supabase_get(table, params)
    except Exception:
        return None


def _count(rows):
    return len(rows) if rows is not None else '–'


def _day(row, column='created_at'):
    return str(row.get(column) or '')[:10]


def dashboard_data(roles, user_id=None):
    today = datetime.now(timezone(timedelta(hours=2))).date()  # Malawi time
    admin = 'admin' in roles
    can = lambda role: admin or role in roles
    data = {'today': f'{today:%A}, {today.day} {today:%B %Y}', 'cards': [], 'growth': [],
            'groups': [], 'requests': [], 'messages': [], 'events': [], 'leader_group': None}

    def card(label, value, icon, link, note=''):
        data['cards'].append(dict(label=label, value=value, icon=icon, link=link, note=note))

    if admin:
        members = _rows('members', {'select': 'id,group_id,email,status,is_active,created_at,joined_at,approved_at'})
        active_members = [m for m in (members or []) if m.get('is_active') is True and m.get('status') == 'active'] if members is not None else None
        pending_members = [m for m in (members or []) if m.get('status') == 'pending'] if members is not None else None
        groups = _rows('family_groups', {'order': 'name.asc'})
        requests = _rows('group_join_requests', {'order': 'created_at.desc'})
        messages = _rows('contact_submissions', {'order': 'created_at.desc'})
        subscribers = _rows('newsletter_subscribers')

        since = (today - timedelta(days=30)).isoformat()
        new = sum(1 for m in active_members or [] if (_day(m, 'approved_at') or _day(m)) >= since)
        card('Active members', _count(active_members), 'fa-users', '/admin/family-groups', f'{new} new in 30 days' if new else '')
        card('Pending approvals', _count(pending_members), 'fa-user-clock', '/admin/family-groups', 'Awaiting review')
        card('Family groups', _count(groups), 'fa-people-roof', '/admin/family-groups')
        unread = None if messages is None else sum(1 for m in messages if not m.get('is_read'))
        card('Unread messages', '–' if unread is None else unread, 'fa-inbox', '/admin/messages',
             f'{len(messages)} in total' if messages else '')
        card('Subscribers', _count(subscribers), 'fa-paper-plane', '/admin/newsletter')

        # Sign-ups per month, last six months
        year, month, months = today.year, today.month, []
        for _ in range(6):
            months.append((year, month))
            year, month = (year, month - 1) if month > 1 else (year - 1, 12)
        for year, month in reversed(months):
            key = f'{year}-{month:02d}'
            data['growth'].append(dict(label=datetime(year, month, 1).strftime('%b'),
                                       value=sum(1 for m in active_members or [] if (_day(m, 'approved_at') or _day(m)).startswith(key))))

        for g in groups or []:
            data['groups'].append(dict(name=g.get('name'), id=g.get('id'),
                                       value=sum(1 for m in active_members or [] if m.get('group_id') == g.get('id'))))
        data['groups'] = sorted(data['groups'], key=lambda g: -g['value'])[:6]

        # Requests waiting: the person is not yet in the group they asked for
        names = {g.get('id'): g.get('name') for g in groups or []}
        joined = {((m.get('email') or '').lower(), m.get('group_id')) for m in active_members or []}
        data['requests'] = [dict(r, group=names.get(r.get('group_id'))) for r in requests or []
                            if r.get('group_id') in names and not r.get('is_contacted')
                            and ((r.get('email') or '').lower(), r.get('group_id')) not in joined]
        card('Pending group requests', '–' if requests is None else len(data['requests']), 'fa-user-clock', '/admin/family-groups')
        data['messages'] = (messages or [])[:4]

    if not admin and user_id:
        assigned = _rows('family_groups', {'leader_user_id': f'eq.{user_id}', 'order': 'name.asc'}) or []
        for group in assigned:
            pending = _rows('group_join_requests', {'group_id': f"eq.{group.get('id')}", 'is_contacted': 'eq.false', 'order': 'created_at.desc'}) or []
            active = _rows('members', {'group_id': f"eq.{group.get('id')}", 'is_active': 'eq.true', 'select': 'id,status,is_active'}) or []
            member_count = sum(1 for m in active if m.get('status') == 'active')
            if data['leader_group'] is None:
                data['leader_group'] = dict(group, member_count=member_count, pending_count=len(pending))
            card(group.get('name') or 'My family group', member_count, 'fa-people-group',
                 f"/admin/family-groups/{group.get('id')}/manage", f"{len(pending)} pending requests")

    if can('sermons'):
        card('Sermons', _count(_rows('sermons')), 'fa-microphone-lines', '/admin/sermons')
    if can('blog'):
        posts = _rows('blog_posts', {'order': 'created_at.desc'})
        news_posts = None if posts is None else [p for p in posts if (p.get('category') or '').lower() in ('news', 'announcement')]
        card('News posts', _count(news_posts), 'fa-bullhorn', '/admin/news',
             f"{sum(1 for p in news_posts if not p.get('published'))} drafts" if news_posts and any(not p.get('published') for p in news_posts) else '')
    if can('events'):
        events = _rows('events', {'order': 'event_date.asc'})
        data['events'] = [e for e in events or [] if _day(e, 'event_date') >= today.isoformat()][:4]
        card('Upcoming events', '–' if events is None else
             sum(1 for e in events if _day(e, 'event_date') >= today.isoformat()), 'fa-calendar-days', '/admin/events')

    data['growth_max'] = max([g['value'] for g in data['growth']] + [1])
    data['group_max'] = max([g['value'] for g in data['groups']] + [1])
    return data
