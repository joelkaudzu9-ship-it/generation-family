from leadership_data import LEVELS, ORGANOGRAM, PRINCIPLES, merged_levels
from siteurl import SITE_URL, configured_site_url
from datetime import datetime, timedelta, timezone
from flask import Flask, render_template, request, redirect, url_for, jsonify, session, flash, make_response, Response, abort
from supabase_client import _briefly_cached
from supabase_client import (
    get_leadership,
    get_ministries,
    get_sermons,
    get_testimonials,
    get_events,
    get_site_settings,
    get_blog_posts,
    get_prayer_rhythms,
    get_family_groups,
    get_marketplace_items,
    get_retreats,
    get_creatives,
    get_media,
    get_section_images,
    get_group_announcements,
    get_group_gallery,
    get_story_sections,
    get_giving_info,
    get_faqs,
    supabase_insert,
    supabase_get,
    supabase_get_one,
    supabase_update
)

from functools import wraps

from admin import admin_bp
import os
from flask_wtf.csrf import CSRFProtect, CSRFError
from markupsafe import escape
from werkzeug.middleware.proxy_fix import ProxyFix
from security import hash_password, verify_password, too_many
import requests
from itsdangerous import URLSafeTimedSerializer, BadData, URLSafeSerializer
import hashlib
from urllib.parse import quote
from cloudinary_client import upload_image
port = int(os.environ.get('PORT', 5000))
app = Flask(__name__)
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0

@app.after_request
def keep_photos_in_browser(response):
    # Photos, fonts and icons are renamed when they change, so browsers can keep them for a month
    if request.path.startswith('/static/') and request.path.lower().endswith(('.webp', '.jpg', '.jpeg', '.png', '.svg', '.woff2', '.ico')):
        response.headers['Cache-Control'] = 'public, max-age=2592000'
    return response
@app.after_request
def browser_safety_headers(response):
    # Stops the site being framed by other sites, sniffed as the wrong file type, or leaking full URLs
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=()')
    if os.getenv('RENDER'):
        response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000')
    if not request.path.startswith('/admin'):
        # Public pages only load their own scripts, and can't be framed, re-based or posted to other sites
        response.headers.setdefault('Content-Security-Policy', "; ".join([
            "default-src 'self'",
            "script-src 'self' 'unsafe-inline'",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: https:",
            "media-src 'self' https:",
            "font-src 'self' data:",
            "connect-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'self'",
        ]))
    else:
        # Admin uses the TinyMCE editor from its CDN, so for now this is report-only (the browser console
        # lists anything it would block) until it has been checked against the live editor.
        response.headers.setdefault('Content-Security-Policy-Report-Only', "; ".join([
            "default-src 'self'",
            "script-src 'self' 'unsafe-inline' https://cdn.tiny.cloud https://cdnjs.cloudflare.com",
            "style-src 'self' 'unsafe-inline' https://cdn.tiny.cloud https://cdnjs.cloudflare.com",
            "img-src 'self' data: blob: https:",
            "media-src 'self' https:",
            "font-src 'self' data: https://cdn.tiny.cloud https://cdnjs.cloudflare.com",
            "connect-src 'self' https://*.tiny.cloud",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'self'",
        ]))
    return response

@app.route('/robots.txt')
def robots_txt():
    base = public_base()
    body = f"User-agent: *\nDisallow: /admin\nDisallow: /member/\nDisallow: /unsubscribe/\nSitemap: {base}/sitemap.xml\n"
    return Response(body, mimetype='text/plain')

@app.route('/sitemap.xml')
def sitemap_xml():
    base = public_base()
    paths = ['/', '/about', '/story', '/giving', '/ministries', '/sermons', '/family-groups', '/events',
             '/retreats', '/resources', '/resources/media', '/blog', '/news', '/testimonials', '/leadership',
             '/leadership/organogram', '/leadership/principles', '/contact', '/faqs', '/marketplace', '/privacy', '/terms']
    if has_content('prayer', get_prayer_rhythms):
        paths.append('/prayer-rhythms')
    if has_content('creatives', get_creatives):
        paths += ['/creatives', '/resources/tgf-music', '/resources/tgf-drama', '/resources/tgf-poems']
    paths += ['/leadership/' + level['slug'] for level in LEVELS]
    urls = ''.join(f'<url><loc>{base}{p}</loc></url>' for p in paths)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return Response(xml, mimetype='application/xml')

app.secret_key = os.environ['FLASK_SECRET_KEY']
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=bool(os.getenv('RENDER')),  # HTTPS-only on Render
    MAX_CONTENT_LENGTH=50 * 1024 * 1024,
    WTF_CSRF_TIME_LIMIT=None,
)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
CSRFProtect(app)
app.register_blueprint(admin_bp)

@app.errorhandler(CSRFError)
def handle_csrf_error(error):
    return 'Your form expired. Go back, refresh the page and try again.', 400


@app.errorhandler(404)
def page_not_found(error):
    return render_template('404.html'), 404


@app.context_processor
def inject_settings():
    return {
        'settings': get_site_settings(),
        'section_images': get_section_images()
    }

def has_content(name, loader):
    """True when a section has anything to show. Assumes yes if the database can't be reached."""
    return _briefly_cached('has:' + name, lambda: bool(loader()), True)


@app.context_processor
def inject_nav_flags():
    # Menu links to sections with nothing in them yet are hidden until content is added
    return {'has_creatives': has_content('creatives', get_creatives)}


@app.context_processor
def inject_member():
    member = None
    if session.get('member_id'):
        try:
            members = supabase_get('members', {'id': f'eq.{session["member_id"]}'})
            member = members[0] if members else None
        except Exception:  # a database hiccup should show a logged-out header, not an error page
            member = None
    return {'current_member': member}


def public_base():
    """The site's address: the one set in SITE_URL, otherwise the address this visitor used."""
    return configured_site_url() or request.url_root.rstrip('/')


@app.context_processor
def inject_site_url():
    return {'site_url': public_base()}


def find_member(email):
    """Look up a member by email, as typed first and then in lower case."""
    email = (email or '').strip()
    for candidate in dict.fromkeys([email, email.lower()]):
        found = supabase_get('members', {'email': f'eq.{candidate}'}) if candidate else []
        if found:
            return found[0]
    return None


def reset_serializer():
    return URLSafeTimedSerializer(app.secret_key, salt='member-password-reset')


def password_fingerprint(member):
    # Changes when the password changes, so a reset link only works once
    return hashlib.sha256((member.get('password') or '').encode()).hexdigest()[:16]


@app.before_request
def limit_form_posts():
    """Slow down password guessing and form spam."""
    if request.method != 'POST':
        return
    path, ip = request.path, request.remote_addr
    account = (request.form.get('email') or request.form.get('username') or '').strip().lower()
    limited = False
    if path in ('/member/login', '/admin/login'):
        limited = too_many(f'login:{account}', 10, 900) or too_many(f'login-ip:{ip}', 100, 900)
    elif path == '/member/forgot-password':
        limited = too_many(f'reset:{account}', 3, 3600) or too_many(f'reset-ip:{ip}', 30, 3600)
    elif path.startswith('/retreats/') and path.endswith('/register'):
        limited = too_many(f'retreat-register:{account}:{ip}', 5, 3600) or too_many(f'retreat-register-ip:{ip}', 25, 3600)
    elif path == '/marketplace/submit':
        limited = too_many(f'marketplace-submit:{session.get("member_id")}:{ip}', 4, 3600)
    elif path in ('/contact', '/subscribe', '/member/signup') or path.endswith(('/join', '/register')):
        limited = too_many(f'form:{path}:{ip}', 30, 600)
    if limited:
        return 'Too many attempts. Please wait a few minutes and try again.', 429


@app.errorhandler(500)
def server_error(error):
    # A plain file: the normal templates need the database, which may be what failed
    with open(os.path.join(app.static_folder, '500.html'), encoding='utf-8') as page:
        return page.read(), 500


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('member_id'):
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('member_login'))
        return f(*args, **kwargs)
    return decorated_function

@app.template_filter('linebreaks')
def linebreaks_filter(value):
    """Convert newlines to <br> tags, preserve paragraphs"""
    if not value:
        return ''
    # Split into paragraphs by double newlines
    value = str(escape(value.replace('\r\n', '\n')))
    paragraphs = value.split('\n\n')
    result = []
    for para in paragraphs:
        if para.strip():
            # Replace single newlines with <br> inside paragraph
            para = para.replace('\n', '<br>')
            result.append(f'<p>{para}</p>')
    return ''.join(result)

@app.template_filter('nice_date')
def nice_date_filter(value):
    try:
        day = datetime.fromisoformat(str(value)[:10])
    except ValueError:
        return ''
    return f'{day.day} {day:%B}' + ('' if day.year == datetime.now().year else f' {day.year}')


@app.template_filter('month_name')
def month_name_filter(value):
    try:
        return datetime.fromisoformat(str(value)[:10]).strftime('%b')
    except ValueError:
        return ''

@app.route('/')
def home():
    settings = get_site_settings()
    leadership = get_leadership()
    ministries = get_ministries()
    testimonials = get_testimonials()
    hero_images = supabase_get('hero_images', {'is_active': 'eq.true', 'order': 'created_at.desc'})
    events = get_events()
    
    # Get the next upcoming event
    today = datetime.now(timezone(timedelta(hours=2))).date().isoformat()  # Malawi time
    next_event = next((e for e in events if str(e.get('event_date') or '') >= today), None)
    
    announcements = [p for p in get_blog_posts() if is_news(p)][:3]
    return render_template(
        'index.html',
        announcements=announcements,
        settings=settings,
        leadership=leadership,
        ministries=ministries,
        testimonials=testimonials,
        hero_images=hero_images,
        next_event=next_event,
        upcoming_events=[e for e in events if str(e.get('event_date') or '')[:10] >= today][:3]
    )

@app.route('/podcast.xml')
def podcast_rss():
    sermons_list = get_sermons()
    settings = get_site_settings()
    
    rss = f'''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel>
    <title>The Generation Family Sermons</title>
    <link>{public_base()}</link>
    <description>Life-changing messages from The Generation Family. A spiritual and growth family raising a generation rooted in faith.</description>
    <language>en</language>
    <itunes:author>The Generation Family</itunes:author>
    <itunes:owner>
    <itunes:email>joelkaudzu9@gmail.com</itunes:email>
    <itunes:name>The Generation Family</itunes:name>
    </itunes:owner>
    <itunes:summary>{settings.get('hero_tagline', 'A Spiritual & Growth Family')}</itunes:summary>
    <itunes:image href="{url_for('static', filename='images/og-image.jpg', _external=True)}"/>
    <itunes:category text="Religion &amp; Spirituality"/>
    <itunes:category text="Christianity"/>
    <itunes:explicit>no</itunes:explicit>
'''
    
    for sermon in sermons_list:
        if sermon.get('audio_url'):
            pub_date = sermon.get('date', '')
            rss += f'''
    <item>
        <title>{sermon.get('title', 'Sermon')}</title>
        <description>{sermon.get('description', '')}</description>
        <itunes:summary>{sermon.get('description', '')}</itunes:summary>
        <itunes:author>{sermon.get('speaker', 'The Generation Family')}</itunes:author>
        <enclosure url="{sermon.get('audio_url')}" length="0" type="audio/mpeg"/>
        <guid>{sermon.get('audio_url')}</guid>
        <pubDate>{pub_date}</pubDate>
    </item>'''
    
    rss += '''
</channel>
</rss>'''
    
    response = make_response(rss)
    response.headers['Content-Type'] = 'application/xml'
    return response

# ==================== ABOUT ====================
@app.route('/about')
def about():
    settings = get_site_settings()
    leadership = get_leadership()
    return render_template('about.html', settings=settings, leadership=leadership)

@app.route('/story')
def story():
    sections = get_story_sections()
    return render_template('story.html', story_sections=sections)

@app.route('/giving')
def giving():
    giving_methods = get_giving_info()
    return render_template('giving.html', giving_methods=giving_methods)

@app.route('/faqs')
def faqs():
    faqs = get_faqs()
    return render_template('faqs.html', faqs=faqs)

# ==================== MINISTRIES ====================
@app.route('/ministries')
def ministries():
    ministries = get_ministries()
    section_images = get_section_images()
    return render_template('ministries.html', ministries=ministries, section_images=section_images)


@app.route('/ministries/<slug>')
def ministry_detail(slug):
    from supabase_client import get_ministries, supabase_get
    
    ministries = get_ministries()
    ministry = next((m for m in ministries if m['slug'] == slug), None)
    
    if not ministry:
        return render_template('404.html'), 404
    
    # Get posts
    posts = supabase_get('ministry_posts', {'ministry_slug': f'eq.{slug}', 'order': 'created_at.desc'})
    
    # Get attachments
    attachments = supabase_get('ministry_attachments', {'ministry_slug': f'eq.{slug}', 'order': 'created_at.desc'})
    section_images = get_section_images()
    
    return render_template('ministry-detail.html', 
                         ministry=ministry, 
                         posts=posts,
                         attachments=attachments,
                         section_images=section_images)


# ==================== SERMONS ====================
@app.route('/sermons')
def sermons():
    sermons_list = get_sermons()
    return render_template('sermons.html', sermons=sermons_list)



# ==================== PRAYER RHYTHMS ====================
@app.route('/prayer-rhythms')
def prayer_rhythms():
    rhythms = get_prayer_rhythms()
    return render_template('prayer-rhythms.html', rhythms=rhythms)

# ==================== FAMILY GROUPS ====================
@app.route('/family-groups')
def family_groups():
    groups = get_family_groups()
    
    # Get current member if logged in
    current_member = None
    pending_requests = {}
    
    if session.get('member_id'):
        members = supabase_get('members', {'id': f'eq.{session["member_id"]}'})
        current_member = members[0] if members else None
        
        if current_member:
            requests = supabase_get('group_join_requests', {'email': f'eq.{current_member["email"]}', 'is_contacted': 'eq.false'})
            for req in requests:
                pending_requests[req['group_id']] = True
    
    return render_template('family-groups.html', 
                         groups=groups, 
                         current_member=current_member,
                         pending_requests=pending_requests)

# ==================== MARKETPLACE ====================
def marketplace_whatsapp_number(value):
    digits = ''.join(char for char in str(value or '') if char.isdigit())
    if len(digits) == 10 and digits.startswith('0'):
        digits = '265' + digits[1:]
    elif len(digits) == 9:
        digits = '265' + digits
    return digits if 7 <= len(digits) <= 15 else ''


@app.route('/marketplace')
def marketplace():
    items = get_marketplace_items()
    listing_base = public_base() + url_for('marketplace')
    for item in items:
        number = marketplace_whatsapp_number(item.get('seller_contact'))
        if number:
            item_url = listing_base + f'#marketplace-item-{item.get("id")}'
            message = (
                f"Hi {item.get('seller_name') or 'there'}, I saw {item.get('title')} on "
                f"The Generation Family Marketplace. Is it still available? {item_url}"
            )
            item['whatsapp_url'] = f'https://wa.me/{number}?text={quote(message)}'

    member = None
    member_group = None
    if session.get('member_id'):
        found = supabase_get('members', {'id': f'eq.{session["member_id"]}', 'limit': '1'})
        member = found[0] if found else None
        if member and member.get('group_id'):
            member_group = supabase_get_one('family_groups', member['group_id'])

    return render_template(
        'marketplace.html', items=items, marketplace_member=member,
        marketplace_group=member_group
    )


@app.route('/marketplace/submit', methods=['POST'])
@login_required
def submit_marketplace_item():
    members = supabase_get('members', {'id': f'eq.{session["member_id"]}', 'limit': '1'})
    member = members[0] if members else None
    if not member or member.get('status') != 'active' or not member.get('is_active'):
        flash('An active member account is required to submit a marketplace listing.', 'warning')
        return redirect(url_for('marketplace'))

    group_id = member.get('group_id')
    group = supabase_get_one('family_groups', group_id) if group_id else None
    if not group:
        flash('You need to belong to a family group before submitting an item. Please contact the team.', 'warning')
        return redirect(url_for('marketplace'))

    title = request.form.get('title', '').strip()
    category = request.form.get('category', '').strip()
    description = request.form.get('description', '').strip()
    price = request.form.get('price', '').strip()
    phone = request.form.get('seller_contact', '').strip()
    whatsapp_number = marketplace_whatsapp_number(phone)

    if (len(title) < 3 or len(title) > 140 or
            category not in ('Goods', 'Services', 'Other') or
            len(description) > 2000 or len(price) > 80 or
            len(phone) > 40 or not whatsapp_number):
        flash('Please check the item name, category and a valid WhatsApp number.', 'error')
        return redirect(url_for('marketplace') + '#submit-listing')

    image_url = ''
    image_file = request.files.get('image')
    if image_file and image_file.filename:
        try:
            upload = upload_image(image_file, folder='generation/marketplace/submissions')
            image_url = upload.get('url', '')
        except Exception:
            app.logger.exception('Marketplace listing image upload failed.')
            flash('The photo could not be uploaded. Please try another image.', 'error')
            return redirect(url_for('marketplace') + '#submit-listing')

    try:
        supabase_insert('marketplace_items', {
            'title': title,
            'category': category,
            'description': description or None,
            'price': price or None,
            'seller_name': member.get('full_name') or session.get('member_name') or 'TGF member',
            'seller_contact': whatsapp_number,
            'image_url': image_url or None,
            'is_available': True,
            'seller_member_id': member['id'],
            'group_id': group_id,
            'approval_status': 'pending'
        })
    except Exception:
        app.logger.exception('Marketplace listing submission failed.')
        flash('We could not submit your listing just now. Please try again.', 'error')
        return redirect(url_for('marketplace') + '#submit-listing')

    flash(f'Your item has been sent to the {group.get("name", "family group")} leader for approval.', 'success')
    return redirect(url_for('marketplace'))

# ==================== RETREATS ====================
def malawi_today():
    return datetime.now(timezone(timedelta(hours=2))).date().isoformat()


@app.route('/retreats')
def retreats():
    all_retreats = get_retreats()
    today = malawi_today()
    upcoming = sorted(
        [r for r in all_retreats if str(r.get('end_date') or r.get('start_date') or '')[:10] >= today],
        key=lambda r: str(r.get('start_date') or '')
    )
    past = sorted(
        [r for r in all_retreats if str(r.get('end_date') or r.get('start_date') or '')[:10] < today],
        key=lambda r: str(r.get('start_date') or ''), reverse=True
    )
    return render_template('retreats.html', retreats=upcoming, past_retreats=past, today=today)


@app.route('/retreats/<int:retreat_id>/register', methods=['POST'])
def register_for_retreat(retreat_id):
    retreat = next((r for r in get_retreats() if int(r.get('id', 0)) == retreat_id), None)
    if not retreat:
        abort(404)

    today = malawi_today()
    if not retreat.get('start_date') or str(retreat['start_date'])[:10] < today:
        flash('Registration for this retreat is closed.', 'error')
        return redirect(url_for('retreats'))

    full_name = request.form.get('full_name', '').strip()
    email = request.form.get('email', '').strip().lower()
    phone = request.form.get('phone', '').strip()
    attendee_type = request.form.get('attendee_type', '').strip().lower()
    family_group = request.form.get('family_group', '').strip()

    if (len(full_name) < 2 or len(full_name) > 160 or
            len(email) > 254 or '@' not in email or '.' not in email.rsplit('@', 1)[-1] or
            len(phone) < 5 or len(phone) > 40 or
            attendee_type not in ('member', 'visitor') or len(family_group) > 120):
        flash('Please check your name, email, phone number and attendee type.', 'error')
        return redirect(url_for('retreats') + f'#register-{retreat_id}')

    try:
        existing = supabase_get('retreat_registrations', {
            'retreat_id': f'eq.{retreat_id}', 'email': f'eq.{email}', 'limit': '1'
        })
        if existing:
            flash('This email is already registered for this retreat. Contact the team if you need to change your details.', 'info')
            return redirect(url_for('retreats') + f'#register-{retreat_id}')

        supabase_insert('retreat_registrations', {
            'retreat_id': retreat_id,
            'full_name': full_name,
            'email': email,
            'phone': phone,
            'attendee_type': attendee_type,
            'family_group': family_group or None,
            'status': 'pending'
        })
    except Exception as error:
        # The database unique index is the final protection against simultaneous duplicate submissions.
        try:
            duplicate = supabase_get('retreat_registrations', {
                'retreat_id': f'eq.{retreat_id}', 'email': f'eq.{email}', 'limit': '1'
            })
        except Exception:
            duplicate = []
        if duplicate:
            flash('This email is already registered for this retreat.', 'info')
        else:
            app.logger.exception('Retreat registration failed: %s', error)
            flash('We could not save your registration just now. Please try again shortly.', 'error')
        return redirect(url_for('retreats') + f'#register-{retreat_id}')

    email_sent = False
    try:
        from brevo_client import send_retreat_registration_confirmation
        email_sent = send_retreat_registration_confirmation(full_name, email, retreat)
    except Exception:
        app.logger.exception('Retreat confirmation email failed.')

    flash(
        'Registration received. A confirmation email has been sent.' if email_sent
        else 'Registration received. The team will follow up with the details.',
        'success'
    )
    return redirect(url_for('retreats') + f'?registered=1#register-{retreat_id}')

# ==================== CREATIVES ====================
@app.route('/creatives')
def creatives():
    creatives = get_creatives()
    return render_template('creatives.html', creatives=creatives)

# ==================== RESOURCES ====================
@app.route('/resources')
def resources():
    return render_template('resources.html')

@app.route('/resources/tgf-music')
def tgf_music():
    music = get_creatives(section='music')
    return render_template('tgf-music.html', items=music)

@app.route('/resources/tgf-drama')
def tgf_drama():
    drama = get_creatives(section='drama')
    return render_template('tgf-drama.html', items=drama)

@app.route('/resources/tgf-poems')
def tgf_poems():
    poems = get_creatives(section='poems')
    return render_template('tgf-poems.html', items=poems)

@app.route('/terms')
def terms():
    return render_template('terms.html')

@app.route('/privacy')
def privacy():
    return render_template('privacy.html')

@app.route('/resources/media')
def resources_media():
    media_items = get_media()
    return render_template('media.html', media_items=media_items)

@app.route('/resources/books')
def books():
    books_items = get_marketplace_items()
    return render_template('books.html', items=books_items)

NEWS_CATEGORIES = ('news', 'announcement')

def is_news(post):
    return (post.get('category') or '').strip().lower() in NEWS_CATEGORIES

@app.route('/blog')
def blog():
    posts = [p for p in get_blog_posts() if not is_news(p)]
    return render_template('blog.html', posts=posts, kind='blog')

@app.route('/news')
def news():
    posts = [p for p in get_blog_posts() if is_news(p)]
    return render_template('blog.html', posts=posts, kind='news')

@app.route('/events')
def events_page():
    today = datetime.now(timezone(timedelta(hours=2))).date().isoformat()  # Malawi time
    events = [e for e in get_events() if e.get('event_date')]
    upcoming = [e for e in events if str(e['event_date'])[:10] >= today]
    past = [e for e in events if str(e['event_date'])[:10] < today][::-1][:6]
    return render_template('events.html', upcoming=upcoming, past=past)

@app.template_filter('post_body')
def post_body(content):
    """Blog text: admin HTML is kept; plain text (with **bold**) becomes tidy paragraphs and headings."""
    import re
    from markupsafe import Markup
    raw = (content or '').strip()
    if re.search(r'<(p|h[1-6]|ul|ol|div|br)[\s>/]', raw, re.I):
        return Markup(raw)
    t = str(escape(raw)).replace('\r\n', '\n')
    t = re.sub(r'[ \t]+(?=\*\*\d+\.)', '\n\n', t)
    out = []
    for para in re.split(r'\n\s*\n', t):
        para = para.strip()
        if not para:
            continue
        m = re.match(r'^\*\*(.{1,90}?)\*\*\s*(.*)$', para, re.S)
        if m:
            out.append('<h2>%s</h2>' % m.group(1).strip())
            para = m.group(2).strip()
            if not para:
                continue
        para = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', para, flags=re.S).replace('\n', '<br>')
        out.append('<p>%s</p>' % para)
    return Markup(''.join(out))

@app.template_filter('read_minutes')
def read_minutes(content):
    import re
    words = len(re.sub(r'<[^>]+>', ' ', content or '').split())
    return max(1, round(words / 200))

# ==================== BLOG ====================
@app.route('/blog/<slug>')
def blog_post(slug):
    posts = supabase_get('blog_posts', {'slug': f'eq.{slug}', 'published': 'eq.true'})
    post = posts[0] if posts else None
    if not post:
        return render_template('404.html'), 404
    more = [p for p in supabase_get('blog_posts', {'published': 'eq.true', 'order': 'created_at.desc', 'limit': '4'}) if p.get('id') != post.get('id')][:2]
    return render_template('blog-detail.html', post=post, more=more)


# ==================== TESTIMONIALS PAGE ====================
# PHASE 4: Added /testimonials route
@app.route('/testimonials')
def testimonies_page():
    testimonials = get_testimonials()
    return render_template('testimonials-page.html', testimonials=testimonials)


@app.route('/testimonials/<int:testimony_id>')
def testimony_detail(testimony_id):
    testimonials = get_testimonials()
    testimony = next((t for t in testimonials if t.get('id') == testimony_id), None)
    if not testimony:
        abort(404)
    more = [t for t in testimonials if t.get('id') != testimony_id][:2]
    return render_template('testimony-detail.html', t=testimony, more=more)


# ==================== LEADERSHIP PAGE ====================
# PHASE 4: Added /leadership route
@app.route('/leadership')
def leadership_page():
    return render_template('leadership-page.html', leaders=get_leadership(), levels=merged_levels(get_site_settings()))

@app.route('/leadership/organogram')
def leadership_organogram():
    return render_template('leadership-detail.html', page='organogram', org=ORGANOGRAM, levels=merged_levels(get_site_settings()))

@app.route('/leadership/principles')
def leadership_principles():
    return render_template('leadership-detail.html', page='principles', principles=PRINCIPLES, levels=merged_levels(get_site_settings()))

@app.route('/leadership/<slug>')
def leadership_level(slug):
    levels = merged_levels(get_site_settings())
    position = next((i for i, level in enumerate(levels) if level['slug'] == slug), None)
    if position is None:
        return render_template('404.html'), 404
    level = levels[position]
    people = get_leadership() if level.get('people') else []
    return render_template('leadership-detail.html', page='level', level=level, number=position + 1, people=people,
                           previous_level=levels[position - 1] if position else None,
                           next_level=levels[position + 1] if position + 1 < len(levels) else None, levels=levels)


# ==================== CONTACT ====================
@app.route('/contact', methods=['GET', 'POST'])
def contact():
    settings = get_site_settings()
    
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        subject = request.form.get('subject')
        message = request.form.get('message')
        
        supabase_insert('contact_submissions', {
            'name': name,
            'email': email,
            'subject': subject,
            'message': message
        })
        
        try:
            from brevo_client import send_contact_notification
            send_contact_notification(name, email, subject, message)
        except Exception as e:
            print(f"Brevo failed: {e}")
        
        return redirect(url_for('contact') + '?success=1')
    
    success = request.args.get('success') == '1'
    return render_template('contact.html', settings=settings, success=success)

def pending_request(group_id, email):
    """True if this email already has an unanswered request for this group."""
    return bool(email) and bool(supabase_get('group_join_requests', {
        'group_id': f'eq.{group_id}', 'email': f'eq.{email}', 'is_contacted': 'eq.false'}))


@app.route('/family-groups/<int:group_id>/join', methods=['POST'])
def submit_join_request(group_id):
    if not any(g['id'] == group_id for g in get_family_groups()):
        return render_template('404.html'), 404

    member = None
    if session.get('member_id'):
        found = supabase_get('members', {'id': f'eq.{session["member_id"]}'})
        member = found[0] if found else None

    if member:
        data = {'name': member['full_name'], 'email': member['email'], 'phone': member.get('phone') or '', 'member_id': member['id']}
    else:
        data = {'name': request.form.get('name', '').strip(), 'email': request.form.get('email', '').strip().lower(),
                'phone': request.form.get('phone', '').strip()}

    if member and member.get('status') == 'active' and member.get('group_id'):
        flash('You are already in a family group.', 'info')
    elif not data['name'] or not data['email']:
        flash('Enter your name and email.', 'error')
    else:
        if not pending_request(group_id, data['email']):
            supabase_insert('group_join_requests', dict(data, group_id=group_id, is_contacted=False))
        flash('Request sent. The group leader will get in touch.', 'success')
    return redirect(url_for('family_group_detail', group_id=group_id))

@app.route('/family-groups/<int:group_id>')
def family_group_detail(group_id):
    groups = get_family_groups()
    group = None
    for g in groups:
        if g['id'] == group_id:
            group = g
            break
    
    if not group:
        return render_template('404.html'), 404
    
    viewer = None
    if session.get('member_id'):
        found = supabase_get('members', {'id': f'eq.{session["member_id"]}'})
        viewer = found[0] if found else None

    if not viewer:
        state = 'guest'
    elif viewer.get('status') == 'active' and viewer.get('group_id') == group_id:
        state = 'member'
    elif viewer.get('status') == 'active' and viewer.get('group_id'):
        state = 'elsewhere'
    elif pending_request(group_id, viewer.get('email')):
        state = 'waiting'
    else:
        state = 'open'

    # Private content is only loaded for members of this group
    announcements = posts = gallery = members = []
    if state == 'member':
        announcements = supabase_get('group_announcements', {'group_id': f'eq.{group_id}', 'order': 'created_at.desc', 'limit': '10'})
        posts = supabase_get('group_posts', {'group_id': f'eq.{group_id}', 'order': 'created_at.desc', 'limit': '20'})
        gallery = supabase_get('group_gallery', {'group_id': f'eq.{group_id}', 'order': 'uploaded_at.desc', 'limit': '12'})
        members = supabase_get('members', {'group_id': f'eq.{group_id}', 'is_active': 'eq.true'})

    return render_template('family-group-detail.html', group=group, state=state,
                           announcements=announcements, posts=posts, gallery=gallery, members=members)

# ==================== MEMBER AUTH ====================
@app.route('/member/signup', methods=['GET', 'POST'])
def member_signup():
    if request.method == 'POST':
        full_name = request.form.get('full_name')
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '')
        password = request.form.get('password', '').strip()
        group_id = request.form.get('group_id')
        
        if not full_name or not email or len(password) < 8:
            groups = get_family_groups()
            return render_template('member-signup.html', groups=groups, error='Enter your name, email and a password of at least 8 characters.')

        if email:
            existing = find_member(email)
            if existing:
                groups = get_family_groups()
                return render_template('member-signup.html', groups=groups, error='That email already has an account. Log in, or reset your password.')
        
        # DON'T add member to members table yet
        # Instead, create a join request first
        
        # Create join request
        join_result = supabase_insert('group_join_requests', {
            'group_id': int(group_id) if group_id else None,
            'name': full_name,
            'email': email,
            'phone': phone,
            'message': f'New member {full_name} requested to join the group.',
            'is_contacted': False
        })
        
        # Log them in but with no group (pending approval)
        # We'll create a member record but keep them inactive until approved
        result = supabase_insert('members', {
            'full_name': full_name,
            'email': email,
            'phone': phone,
            'password': hash_password(password),
            'group_id': None,  # No group until approved
            'status': 'pending',
            'is_active': False
        })
        
        member_id = result[0]['id']
        session['member_id'] = member_id
        session['member_name'] = full_name
        group = next((g for g in get_family_groups() if str(g['id']) == str(group_id)), None)
        flash(f"Request sent to {group['name']}." if group else 'Account created.', 'success')
        
        return redirect(url_for('member_dashboard'))
    
    groups = get_family_groups()
    return render_template('member-signup.html', groups=groups)

@app.route('/member/login', methods=['GET', 'POST'])
def member_login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '').strip()
        
        member = find_member(email)
        # Members still awaiting approval can log in to see their status
        if member and not (member.get('is_active') or member.get('status') == 'pending'):
            member = None

        ok, needs_rehash = verify_password(member.get('password'), password) if member else (False, False)
        if ok:
            if needs_rehash:
                supabase_update('members', member['id'], {'password': hash_password(password)})
            session.clear()
            session['member_id'] = member['id']
            session['member_name'] = member['full_name']
            flash(f'Welcome back, {member["full_name"]}!', 'success')
            target = request.args.get('redirect', '')
            if target.startswith('/') and not target.startswith('//') and '\\' not in target:
                return redirect(target)
            return redirect(url_for('member_dashboard'))
        
        return render_template('member-login.html', error="That email and password don't match.")
    
    return render_template('member-login.html')


@app.route('/member/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method != 'POST':
        return render_template('member-forgot.html')

    member = find_member(request.form.get('email'))
    if member:
        token = reset_serializer().dumps([member['id'], password_fingerprint(member)])
        link = SITE_URL + url_for('reset_password', token=token)
        try:
            from brevo_client import send_password_reset
            if not send_password_reset(member['email'], member.get('full_name', ''), link):
                print('Password reset email was not accepted by Brevo')
        except Exception as e:
            print(f'Password reset email failed: {e}')
    # Same answer either way, so nobody can find out who has an account
    return render_template('member-forgot.html', sent=True)


@app.route('/member/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    member = None
    try:
        member_id, fingerprint = reset_serializer().loads(token, max_age=3600)
        found = supabase_get('members', {'id': f'eq.{int(member_id)}'})
        if found and password_fingerprint(found[0]) == fingerprint:
            member = found[0]
    except (BadData, ValueError, TypeError):
        pass

    if not member:
        return render_template('member-reset.html', expired=True), 400

    error = None
    if request.method == 'POST':
        password = request.form.get('password', '').strip()
        if len(password) < 8:
            error = 'Use at least 8 characters.'
        else:
            supabase_update('members', member['id'], {'password': hash_password(password)})
            flash('Password changed. Log in with your new password.', 'success')
            return redirect(url_for('member_login'))
    return render_template('member-reset.html', error=error)


@app.route('/member/logout')
def member_logout():
    session.pop('member_id', None)
    session.pop('member_name', None)
    flash('You have been logged out.', 'info')
    return redirect('/')

@app.route('/member/dashboard')
def member_dashboard():
    if not session.get('member_id'):
        return redirect(url_for('member_login'))
    
    member_id = session['member_id']
    
    members = supabase_get('members', {'id': f'eq.{member_id}'})
    member = members[0] if members else None

    if not member:
        session.pop('member_id', None)
        session.pop('member_name', None)
        return redirect(url_for('member_login'))
    
    # Not approved yet: show where their request has got to
    if member.get('status') != 'active':
        requests = supabase_get('group_join_requests', {'email': f'eq.{member["email"]}', 'order': 'created_at.desc'})
        wanted = requests[0].get('group_id') if requests else None
        group = next((g for g in get_family_groups() if g['id'] == wanted), None)
        return render_template('member-pending.html', member=member, group=group)
    
    # One page for "inside my group"
    if any(g['id'] == member.get('group_id') for g in get_family_groups()):
        return redirect(url_for('family_group_detail', group_id=member['group_id']))

    group = None
    announcements = []
    posts = []
    gallery = []
    
    if member and member.get('group_id'):
        groups = supabase_get('family_groups', {'id': f'eq.{member["group_id"]}'})
        group = groups[0] if groups else None
        
        if group:
            announcements = supabase_get('group_announcements', {'group_id': f'eq.{group["id"]}', 'order': 'created_at.desc', 'limit': '10'})
            posts = supabase_get('group_posts', {'group_id': f'eq.{group["id"]}', 'order': 'created_at.desc', 'limit': '20'})
            gallery = supabase_get('group_gallery', {'group_id': f'eq.{group["id"]}', 'order': 'uploaded_at.desc', 'limit': '12'})
    
    return render_template('member-dashboard.html', 
                         group=group,
                         announcements=announcements,
                         posts=posts,
                         gallery=gallery)
    
@app.route('/unsubscribe/<token>', methods=['GET', 'POST'])
def unsubscribe(token):
    try:
        email = URLSafeSerializer(app.secret_key, salt='unsubscribe').loads(token)
    except BadData:
        return render_template('unsubscribe.html', state='invalid'), 400
    # A button press, not the link itself, so email scanners cannot unsubscribe people
    state = 'confirm'
    if request.method == 'POST':
        from brevo_client import remove_subscriber
        try:
            state = 'done' if remove_subscriber(email) else 'failed'
        except requests.RequestException:
            state = 'failed'
    return render_template('unsubscribe.html', state=state, email=email)


@app.route('/subscribe', methods=['POST'])
def subscribe():
    email = request.form.get('email')
    
    if email:
        try:
            supabase_insert('newsletter_subscribers', {'email': email})
        except:
            pass
        
        try:
            from brevo_client import add_subscriber_to_brevo
            add_subscriber_to_brevo(email)
        except Exception as e:
            print(f"Brevo add subscriber failed: {e}")
        
        try:
            from brevo_client import send_subscriber_welcome
            send_subscriber_welcome(email)
        except Exception as e:
            print(f"Brevo welcome email failed: {e}")
        
        return jsonify({'status': 'success', 'message': 'Subscribed!'})
    
    return jsonify({'status': 'error', 'message': 'Email required.'})


if __name__ == '__main__':
    app.run(debug=os.getenv('FLASK_DEBUG') == '1')