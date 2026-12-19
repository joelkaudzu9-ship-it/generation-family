"""Pages for each level of The Generation Family leadership structure.
The wording comes from the organisation's own governance text."""

LEVELS = [
    {'slug': 'the-bible', 'name': 'The Bible', 'note': 'The final authority', 'icon': 'fa-book-bible',
     'summary': 'God’s Word is the ultimate authority over the movement.',
     'body': ['All leadership decisions at every level must be grounded in Scripture. Meetings, policies, and resolutions should demonstrate clear biblical inference, ensuring that God’s Word remains the ultimate authority over the movement.',
              'Above the vision, above every team and above every leader stands the Bible as the final standard.']},
    {'slug': 'advisory-board', 'name': 'Advisory Board', 'note': 'Independent accountability', 'icon': 'fa-scale-balanced',
     'summary': 'An independent board that holds the Senior Leadership Team accountable.',
     'body': ['The actions, conduct, and performance of the Senior Leadership Team are guided by an Independent Advisory Board.'],
     'list_title': 'Areas of accountability',
     'list': ['Theological accuracy', 'Abuse of any kind, including financial, sexual, authority-related, and relational abuse', 'Progress and performance toward periodic organisational goals'],
     'note_box': 'The Board’s membership and contact information will be published here once confirmed by The Generation Family.'},
    {'slug': 'senior-leadership-team', 'name': 'Senior Leadership Team', 'short': 'SLT', 'note': 'Guided by the Advisory Board', 'icon': 'fa-crown',
     'summary': 'The team that carries the vision of The Generation Family.',
     'body': ['The vision of The Generation takes precedence over personal preferences, departmental agendas, or group interests. Every member and leader submits to the vision, and the Senior Leadership Team is accountable for advancing, protecting, and preserving it.'],
     'list_title': 'Roles',
     'list': ['Senior Leader', 'Snr Associate Leader', 'Jnr Associate Senior Leader', 'Administrator'],
     'people': True},
    {'slug': 'middle-leadership-team', 'name': 'Middle Leadership Team', 'short': 'MLT', 'note': 'Ministry Heads', 'icon': 'fa-people-group',
     'summary': 'The Ministry Heads who lead each area of the family.',
     'body': ['Ministry Heads are positioned above technical teams. Group Heads serve as pastoral and leadership overseers, offering spiritual direction, mentorship, and governance.'],
     'list_title': 'Ministries',
     'list': ['Foundation School', 'Advance', 'Men’s Ministry', 'Ladies’ Ministry', 'Campus Ministry', 'Canvas', 'Worship Ministry', 'Media Ministry']},
    {'slug': 'technical-leadership-team', 'name': 'Technical Leadership Team', 'short': 'TLT', 'note': 'Serving under each Ministry Head', 'icon': 'fa-gears',
     'summary': 'The people who make each ministry run.',
     'body': ['The technical team refers to the individuals who function under each Ministry Head. They carry out the day-to-day work of their ministry and are led by the Ministry Head above them.']},
    {'slug': 'foundation-school-graduates', 'name': 'Foundation School Graduates', 'short': 'FSG Members', 'note': 'Eligible for leadership', 'icon': 'fa-graduation-cap',
     'summary': 'The membership category from which leaders are appointed.',
     'body': ['Foundation School Graduates (FSG Members) are one of the two membership classifications of The Generation Family.', 'Only FSG Members are eligible for appointments into leadership roles across the organisation.']},
    {'slug': 'affiliate-members', 'name': 'Affiliate Members', 'note': 'Part of the family', 'icon': 'fa-handshake-angle',
     'summary': 'The second membership classification of the family.',
     'body': ['Affiliate Members are the second of the two membership classifications of The Generation Family.', 'Appointments into leadership roles are open to FSG Members only.']},
]

ORGANOGRAM = {
    'roles': ['Senior Leader', 'Snr Associate Leader', 'Jnr Associate Senior Leader', 'Administrator'],
    'ministries': [
        {'name': 'Foundation School', 'items': []},
        {'name': 'Advance', 'items': ['Advance Ministries (Family Groups)', 'Business Development', 'Social Enterprising', 'Digital Technologies Ministries']},
        {'name': 'Men’s Ministry', 'items': []},
        {'name': 'Ladies’ Ministry', 'items': []},
        {'name': 'Campus Ministry', 'items': ['KUHeS BT', 'KUHeS LL', 'KUHeS Kameza', 'MUST', 'UNIMA', 'MUBAS', 'MZUNI', 'LUANAR']},
        {'name': 'Canvas', 'items': ['Music Ministry', 'Poetry & Spoken Word', 'Drama Ministry']},
        {'name': 'Worship Ministry', 'items': []},
        {'name': 'Media Ministry', 'items': []},
    ],
}

PRINCIPLES = [
    ('Biblical Authority as the Final Standard', 'All leadership decisions at every level must be grounded in Scripture. Meetings, policies, and resolutions should demonstrate clear biblical inference, ensuring that God’s Word remains the ultimate authority over the movement.'),
    ('Vision Above Individual or Group Interests', 'The vision of The Generation takes precedence over personal preferences, departmental agendas, or group interests. Every member and leader must submit to the vision, and all decisions must be evaluated based on how well they advance, protect, and preserve that vision.'),
    ('Independent Advisory Board for Accountability', 'The actions, conduct, and performance of the Senior Leadership Team are guided by an Independent Advisory Board. Its areas of accountability include theological accuracy; abuse of any kind, including financial, sexual, authority-related, and relational abuse; and progress and performance toward periodic organisational goals.'),
    ('Ministry Heads Above Technical Teams', 'Ministry Heads are positioned above technical teams. The technical team refers to the individuals who function under each Ministry Head. Group Heads serve as pastoral and leadership overseers, offering spiritual direction, mentorship, and governance.'),
    ('Two Membership Categories: Affiliate & FSG Members', 'TGF members are divided into two distinct classifications: Foundation School Graduates (FSG Members) and Affiliate Members. Only FSG Members are eligible for appointments into leadership roles across the organisation.'),
]


# ---- Text edited in Admin ----------------------------------------------------------------
# Each level's edits are kept as JSON in the site settings under leadership_level_<slug>.
# Anything not edited, and any level whose edits are removed, falls back to the wording above.
import json

LEVEL_SETTING = 'leadership_level_'
EDITABLE = ('summary', 'body', 'list_title', 'list', 'note_box')


def merged_levels(settings):
    """LEVELS with any text edited in Admin applied. Bad or missing edits are ignored."""
    levels = []
    for level in LEVELS:
        merged = dict(level)
        raw = (settings or {}).get(LEVEL_SETTING + level['slug'])
        try:
            edits = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            edits = {}
        if isinstance(edits, dict):
            for key in EDITABLE:
                value = edits.get(key)
                if key in ('body', 'list'):
                    if isinstance(value, list):
                        merged[key] = [str(item) for item in value if str(item).strip()]
                elif isinstance(value, str):
                    merged[key] = value.strip()
        levels.append(merged)
    return levels


def edits_from_form(form):
    """Clean values from the Admin form, as a dict ready to store."""
    def lines(text, limit, blank_line=False):
        parts = (text or '').replace('\r', '').split('\n\n' if blank_line else '\n')
        return [part.strip()[:limit] for part in parts if part.strip()][:30]
    return {
        'summary': (form.get('summary') or '').strip()[:300],
        'body': lines(form.get('body'), 2000, blank_line=True),
        'list_title': (form.get('list_title') or '').strip()[:120],
        'list': lines(form.get('list'), 200),
        'note_box': (form.get('note_box') or '').strip()[:500],
    }
