from datetime import datetime, timedelta, timezone
from flask import Flask, render_template, request, redirect, url_for, jsonify, session, flash, make_response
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
    get_group_members,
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
from security import hash_password, verify_password, make_reset_token, read_reset_token, too_many_attempts
port = int(os.environ.get('PORT', 5000))
app = Flask(__name__)
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0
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


@app.errorhandler(500)
def server_error(error):
    return render_template('500.html'), 500


@app.context_processor
def inject_settings():
    return {
        'settings': get_site_settings(),
        'section_images': get_section_images()
    }

@app.context_processor
def inject_member():
    member = None
    if session.get('member_id'):
        members = supabase_get('members', {'id': f'eq.{session["member_id"]}'})
        member = members[0] if members else None
    return {'current_member': member}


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

@app.template_filter('month_name')
def month_name_filter(value):
    try:
        return datetime.fromisoformat(str(value)[:10]).strftime('%b')
    except ValueError:
        return ''

@app.route('/')
def home():
    hero_images = supabase_get('hero_images', {'is_active': 'eq.true', 'order': 'created_at.desc'})
    testimonials = get_testimonials()
    sermons = get_sermons()

    # Family groups, grouped by city
    cities = {}
    for g in get_family_groups():
        cities.setdefault((g.get('city') or 'Other').strip() or 'Other', []).append(g)

    # Next upcoming event (Malawi time)
    today = datetime.now(timezone(timedelta(hours=2))).date().isoformat()
    next_event = next((e for e in get_events() if str(e.get('event_date') or '') >= today), None)

    return render_template(
        'index.html',
        hero_images=hero_images,
        city_groups=sorted(cities.items()),
        latest_sermon=sermons[0] if sermons else None,
        next_event=next_event,
        testimony=testimonials[0] if testimonials else None
    )

@app.route('/podcast.xml')
def podcast_rss():
    sermons_list = get_sermons()
    settings = get_site_settings()
    
    rss = f'''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel>
    <title>The Generation Family Sermons</title>
    <link>https://generation-family.onrender.com</link>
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
    return render_template('ministries.html', ministries=ministries)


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
    
    return render_template('ministry-detail.html', 
                         ministry=ministry, 
                         posts=posts,
                         attachments=attachments)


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
@app.route('/marketplace')
def marketplace():
    items = get_marketplace_items()
    return render_template('marketplace.html', items=items)

# ==================== RETREATS ====================
@app.route('/retreats')
def retreats():
    retreats = get_retreats()
    return render_template('retreats.html', retreats=retreats)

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

@app.route('/resources/apparel')
def apparel():
    apparel_items = get_marketplace_items()
    return render_template('apparel.html', items=apparel_items)

@app.route('/resources/books')
def books():
    books_items = get_marketplace_items()
    return render_template('books.html', items=books_items)

@app.route('/blog')
def blog():
    posts = get_blog_posts()
    return render_template('blog.html', posts=posts)

# ==================== BLOG ====================
@app.route('/blog/<slug>')
def blog_post(slug):
    posts = supabase_get('blog_posts', {'slug': f'eq.{slug}', 'published': 'eq.true'})
    post = posts[0] if posts else None
    if not post:
        return render_template('404.html'), 404
    recent_posts = supabase_get('blog_posts', {'published': 'eq.true', 'order': 'created_at.desc', 'limit': '3'})
    return render_template('blog-detail.html', post=post, recent_posts=recent_posts)


# ==================== TESTIMONIALS PAGE ====================
# PHASE 4: Added /testimonials route
@app.route('/testimonials')
def testimonies_page():
    testimonials = get_testimonials()
    return render_template('testimonials-page.html', testimonials=testimonials)


# ==================== LEADERSHIP PAGE ====================
# PHASE 4: Added /leadership route
@app.route('/leadership')
def leadership_page():
    leaders = get_leadership()
    return render_template('leadership-page.html', leaders=leaders)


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

@app.route('/family-groups/<int:group_id>/join', methods=['POST'])
def submit_join_request(group_id):
    name = request.form.get('name')
    email = request.form.get('email')
    phone = request.form.get('phone')
    message = request.form.get('message')
    
    if name:
        supabase_insert('group_join_requests', {
            'group_id': group_id,
            'name': name,
            'email': email,
            'phone': phone,
            'message': message
        })
        flash('Join request sent! The group leader will contact you.', 'success')
    return redirect(url_for('family_groups'))

@app.route('/family-groups/<int:group_id>/request-join', methods=['POST'])
@login_required
def request_join_group(group_id):
    member_id = session['member_id']
    
    # Get member details
    members = supabase_get('members', {'id': f'eq.{member_id}'})
    member = members[0] if members else None
    
    if not member:
        flash('Member not found.', 'error')
        return redirect(url_for('family_groups'))
    
    # Check if already has a group
    if member.get('group_id'):
        flash('You are already a member of a family group.', 'error')
        return redirect(url_for('family_groups'))
    
    # Check if already requested this group
    existing = supabase_get('group_join_requests', {
        'email': f'eq.{member["email"]}',
        'group_id': f'eq.{group_id}'
    })
    
    if existing and len(existing) > 0:
        flash('You already have a pending request for this group.', 'info')
        return redirect(url_for('family_groups'))
    
    # Get group info for the flash message
    group = supabase_get_one('family_groups', group_id)
    group_name = group['name'] if group else 'the group'
    
    # Create join request
    supabase_insert('group_join_requests', {
        'group_id': group_id,
        'name': member['full_name'],
        'email': member['email'],
        'phone': member.get('phone', ''),
        'member_id': member_id,
        'message': f'Member {member["full_name"]} requested to join {group_name}.',
        'is_contacted': False
    })
    
    flash(f'Join request sent to {group_name}! The group leader will review your request.', 'success')
    return redirect(url_for('family_groups'))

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
    
    announcements = supabase_get('group_announcements', {'group_id': f'eq.{group_id}', 'order': 'created_at.desc', 'limit': '5'})
    posts = supabase_get('group_posts', {'group_id': f'eq.{group_id}', 'order': 'created_at.desc', 'limit': '10'})
    gallery = supabase_get('group_gallery', {'group_id': f'eq.{group_id}', 'order': 'uploaded_at.desc', 'limit': '12'})
    
    # Get members directly from members table (one-to-one)
    members = supabase_get('members', {'group_id': f'eq.{group_id}', 'is_active': 'eq.true'})
    
    viewer = None
    if session.get('member_id'):
        found = supabase_get('members', {'id': f'eq.{session["member_id"]}'})
        viewer = found[0] if found else None
    is_member = bool(viewer and viewer.get('status') == 'active' and viewer.get('group_id') == group_id)

    return render_template('family-group-detail.html',
                         group=group,
                         is_member=is_member,
                         announcements=announcements,
                         members=members,
                         gallery=gallery,
                         posts=posts)

# ==================== MEMBER AUTH ====================
def find_member_by_email(email):
    """Look a member up by email, ignoring capital letters in what was typed."""
    for candidate in dict.fromkeys([email.lower(), email]):
        found = supabase_get('members', {'email': f'eq.{candidate}'})
        if found:
            return found[0]
    return None


def client_ip():
    return request.remote_addr or 'unknown'


def safe_redirect_target():
    target = request.args.get('redirect', '')
    if target.startswith('/') and not target.startswith('//') and '\\' not in target:
        return target
    return None


@app.route('/member/signup', methods=['GET', 'POST'])
def member_signup():
    groups = get_family_groups()
    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '').strip()
        password = request.form.get('password', '').strip()
        group_id = request.form.get('group_id', '').strip()

        def fail(message):
            return render_template('member-signup.html', groups=groups, error=message)

        if too_many_attempts(f'signup:{client_ip()}', limit=10, window=3600):
            return fail('Too many attempts. Please wait a little while and try again.')
        if not full_name or '@' not in email or len(password) < 8:
            return fail('Enter your name, email and a password of at least 8 characters.')
        if group_id and not group_id.isdigit():
            return fail('Please choose a valid family group.')

        existing = find_member_by_email(email)
        if existing:
            if not existing.get('password'):
                return fail('This email was approved by a group leader but has no password yet. Use "Forgot password" on the login page to set one.')
            if existing.get('status') == 'pending':
                return fail('You have already applied with this email. Log in to see where your request stands.')
            return fail('This email is already registered. Log in, or use "Forgot password" if you cannot remember it.')

        group = None
        if group_id:
            group = next((g for g in groups if str(g.get('id')) == group_id), None)
            if not group:
                return fail('Please choose a valid family group.')

        # With a group chosen the leader must approve; without one the person is a member straight away.
        needs_approval = group is not None
        result = supabase_insert('members', {
            'full_name': full_name,
            'email': email,
            'phone': phone,
            'password': hash_password(password),
            'group_id': None,
            'status': 'pending' if needs_approval else 'active',
            'is_active': not needs_approval
        })
        member_id = result[0]['id']

        if needs_approval:
            supabase_insert('group_join_requests', {
                'group_id': int(group_id),
                'name': full_name,
                'email': email,
                'phone': phone,
                'member_id': member_id,
                'message': f'{full_name} signed up and asked to join {group.get("name", "this group")}.',
                'is_contacted': False
            })
            flash('Your request has been sent to the group leader. You will get an email once you are approved.', 'info')
        else:
            flash('Welcome to the family! Browse the family groups to find yours.', 'success')

        session.clear()
        session['member_id'] = member_id
        session['member_name'] = full_name
        return redirect(url_for('member_dashboard'))

    return render_template('member-signup.html', groups=groups)


@app.route('/member/login', methods=['GET', 'POST'])
def member_login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '').strip()

        if too_many_attempts(f'login:{client_ip()}', limit=10, window=600) or \
                too_many_attempts(f'login-email:{email.lower()}', limit=8, window=600):
            return render_template('member-login.html', error='Too many attempts. Please wait a few minutes and try again.'), 429

        member = find_member_by_email(email) if email else None
        ok, needs_rehash = verify_password(member.get('password'), password) if member else (False, False)
        if not ok:
            return render_template('member-login.html', error='Email or password is not correct. If you cannot remember it, use "Forgot password".')

        status = member.get('status')
        if status == 'rejected' or (status != 'pending' and not member.get('is_active')):
            return render_template('member-login.html', error='This account is not active. Please contact us if you think this is a mistake.')

        if needs_rehash:
            supabase_update('members', member['id'], {'password': hash_password(password)})
        session.clear()
        session['member_id'] = member['id']
        session['member_name'] = member['full_name']
        if status == 'pending':
            return redirect(url_for('member_dashboard'))
        flash(f'Welcome back, {member["full_name"]}!', 'success')
        return redirect(safe_redirect_target() or url_for('member_dashboard'))

    return render_template('member-login.html')


@app.route('/member/forgot-password', methods=['GET', 'POST'])
def member_forgot_password():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        message = 'If that email belongs to a member, a reset link is on its way. It works for one hour.'
        if too_many_attempts(f'forgot:{client_ip()}', limit=5, window=3600) or \
                too_many_attempts(f'forgot-email:{email.lower()}', limit=3, window=3600):
            return render_template('member-forgot.html', error='Too many requests. Please wait a while and try again.'), 429
        member = find_member_by_email(email) if email else None
        if member and member.get('status') != 'rejected':
            token = make_reset_token(app.secret_key, member)
            link = url_for('member_reset_password', token=token, _external=True)
            try:
                from brevo_client import send_password_reset_email
                send_password_reset_email(member['email'], member.get('full_name'), link)
            except Exception as e:
                print(f'Password reset email failed: {e}')
        return render_template('member-forgot.html', sent=message)
    return render_template('member-forgot.html')


@app.route('/member/reset-password/<token>', methods=['GET', 'POST'])
def member_reset_password(token):
    payload = read_reset_token(app.secret_key, token)
    member = supabase_get_one('members', payload['id']) if payload else None
    if not member or (member.get('password') or '')[-12:] != payload.get('fp'):
        return render_template('member-forgot.html', error='This reset link is not valid any more. Ask for a new one below.'), 400
    if request.method == 'POST':
        password = request.form.get('password', '').strip()
        confirm = request.form.get('confirm', '').strip()
        if len(password) < 8:
            return render_template('member-reset.html', error='Your password must be at least 8 characters.')
        if password != confirm:
            return render_template('member-reset.html', error='The two passwords do not match.')
        supabase_update('members', member['id'], {'password': hash_password(password)})
        session.clear()
        flash('Your password has been changed. You can log in now.', 'success')
        return redirect(url_for('member_login'))
    return render_template('member-reset.html')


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
    
    # Check if member has a pending join request
    if member:
        pending_requests = supabase_get('group_join_requests', {
            'email': f'eq.{member["email"]}',
            'is_contacted': 'eq.false'
        })
        
        if pending_requests and member.get('status') == 'pending':
            flash('Your membership request is pending approval by the group leader.', 'warning')
            return render_template('member-pending.html', member=member, pending_request=pending_requests[0])
    
    # Check if member is approved
    if member and member.get('status') != 'active':
        flash('Your membership is pending approval by the group leader.', 'warning')
        return render_template('member-pending.html', member=member)
    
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