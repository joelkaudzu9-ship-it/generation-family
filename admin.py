import activity
import event_links
import csv
import io
import json
import re
from flask import Blueprint, render_template, request, redirect, url_for, session, jsonify, flash, abort, current_app, Response
from itsdangerous import URLSafeSerializer
from functools import wraps
import os
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from supabase_client import (
    supabase_get,
    supabase_get_one,
    supabase_insert,
    supabase_update,
    supabase_delete,
    get_site_settings,
    get_ministries  
)
from cloudinary_client import upload_image, upload_audio, delete_upload
from security import hash_password, verify_password
from admin_dashboard import dashboard_data, nav_for
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone

load_dotenv()

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')
activity.attach(admin_bp)

@admin_bp.context_processor
def admin_navigation():
    user = session.get('admin_user') or {}
    return {'admin_nav': nav_for(user.get('roles', []), user.get('id'))}

# ==================== TOAST HELPER ====================
def add_toast(response, message, type='success'):
    """Add toast message to response via cookie"""
    response.set_cookie('toast_message', message, max_age=5, path='/')
    response.set_cookie('toast_type', type, max_age=5, path='/')
    return response

def redirect_with_toast(endpoint, message, type='success', **kwargs):
    """Redirect and show the message as a toast on whichever page comes next."""
    flash(message, type)
    if endpoint == 'admin.dashboard' and request.method == 'POST':
        # Stay on the page the person was working on
        previous = urlparse(request.referrer or '')
        if previous.netloc == request.host and previous.path.startswith('/admin/') and previous.path != '/admin/login':
            # After saving an edit, go back to the list
            return redirect(re.sub(r'/\d+/edit$', '', previous.path))
    return redirect(url_for(endpoint, **kwargs))

def blank_nulls(record):
    """Empty database values must show as empty boxes, not the word None."""
    if record is None:
        abort(404)
    return {key: '' if value is None else value for key, value in record.items()}

# ==================== LOGIN DECORATOR ====================
def _refresh_admin_session():
    """Revalidate the administrator on every protected request."""
    if not session.get('admin_logged_in'):
        return False
    user_id = (session.get('admin_user') or {}).get('id')
    if not user_id:
        session.clear()
        return False
    try:
        users = supabase_get('admin_users', {
            'id': f'eq.{user_id}', 'is_active': 'eq.true',
            'select': 'id,username,display_name,role,roles,department,is_active'
        })
    except Exception:
        # Fail closed when the account cannot be revalidated.
        session.clear()
        return False
    if not users:
        session.clear()
        return False
    user = users[0]
    raw_roles = user.get('roles') or user.get('role') or 'user'
    if isinstance(raw_roles, list):
        roles = raw_roles
    else:
        roles = [part.strip().strip('{}"') for part in str(raw_roles).split(',') if part.strip()]
    session['admin_user'] = {
        'id': user['id'], 'username': user.get('username', ''),
        'display_name': user.get('display_name', ''),
        'role': user.get('role') or (roles[0] if roles else 'user'),
        'roles': roles, 'department': user.get('department', '')
    }
    return True


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not _refresh_admin_session():
            return redirect(url_for('admin.login'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(*allowed_roles):
    """Restrict access to specific roles. 'admin' can access everything."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not _refresh_admin_session():
                return redirect(url_for('admin.login'))
            
            user = session.get('admin_user', {})
            user_roles = user.get('roles', [])
            
            # Admin role can access everything
            if 'admin' in user_roles:
                return f(*args, **kwargs)
            
            # Check if any of the user's roles match allowed roles
            for role in user_roles:
                if role in allowed_roles:
                    return f(*args, **kwargs)
            
            return redirect(url_for('admin.dashboard'))
        return decorated_function
    return decorator

def group_leader_required(f):
    """Admins, or the leader assigned to this family group."""
    @wraps(f)
    def decorated_function(group_id, **kwargs):
        if not _refresh_admin_session():
            return redirect(url_for('admin.login'))
        user = session.get('admin_user', {})
        if 'admin' not in user.get('roles', []):
            group = supabase_get_one('family_groups', group_id)
            if not group or str(group.get('leader_user_id')) != str(user.get('id')):
                return redirect(url_for('admin.dashboard'))
        return f(group_id=group_id, **kwargs)
    return decorated_function

def in_group(table, record_id, group_id):
    """Stop a leader acting on another group's records by changing the ID in the URL."""
    record = supabase_get_one(table, record_id)
    if not record or record.get('group_id') != group_id:
        abort(404)
    return record

# ==================== LOGIN ====================
@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        
        # Check against database
        users = supabase_get('admin_users', {'username': f'eq.{username}', 'is_active': 'eq.true'})
        
        ok, needs_rehash = verify_password(users[0].get('password'), password) if users else (False, False)
        if ok:
            user = users[0]
            if needs_rehash:
                supabase_update('admin_users', user['id'], {'password': hash_password(password)})
            session.clear()
            
            # Parse roles from plain text field
            roles_str = user.get('roles', '')
            if roles_str:
                roles = [r.strip() for r in roles_str.split(',') if r.strip()]
            else:
                roles = [user.get('role', 'user')]
            
            session['admin_logged_in'] = True
            session['admin_user'] = {
                'id': user['id'],
                'username': user['username'],
                'display_name': user['display_name'],
                'role': roles[0] if roles else 'user',
                'roles': roles,
                'department': user.get('department', '')
            }
            return redirect_with_toast('admin.dashboard', f'Welcome back, {user["display_name"]}!', 'success')
        else:
            error = 'Invalid username or password.'
    
    return render_template('admin/login.html', error=error)

@admin_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    session.pop('admin_logged_in', None)
    session.pop('admin_user', None)
    response = redirect(url_for('admin.login'))
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate, private'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return add_toast(response, 'You have been logged out.', 'info')

# ==================== DASHBOARD ====================
@admin_bp.route('/')
@login_required
def dashboard():
    # Check for toast cookies and display them
    toast_message = request.cookies.get('toast_message')
    toast_type = request.cookies.get('toast_type', 'success')
    user = session.get('admin_user', {})
    roles = user.get('roles', [])
    return render_template('admin/dashboard.html', d=dashboard_data(roles, user.get('id')), toast_message=toast_message, toast_type=toast_type)

# ==================== SITE SETTINGS ====================
@admin_bp.route('/settings', methods=['GET', 'POST'])
@role_required('admin')
def settings():
    error = None
    
    if request.method == 'POST':
        updates = {
            'mission': request.form.get('mission'),
            'vision': request.form.get('vision'),
            'values': request.form.get('values'),
            'lives_impacted': request.form.get('lives_impacted'),
            'years_in_existence': request.form.get('years_in_existence'),
            'cities': request.form.get('cities'),
            'meetings_held': request.form.get('meetings_held'),
            'mandate': request.form.get('mandate'),
            'motto': request.form.get('motto'),
            'year_theme': request.form.get('year_theme'),
            'hero_tagline': request.form.get('hero_tagline'),
            'church_address': request.form.get('church_address'),
            'church_phone': request.form.get('church_phone'),
            'church_email': request.form.get('church_email'),
            'about_intro': request.form.get('about_intro'),
            'about_description': request.form.get('about_description'),
        }
        
        for key, value in updates.items():
            if value is not None:
                try:
                    existing = supabase_get('site_settings', {'setting_key': f'eq.{key}'})
                    if existing:
                        supabase_update('site_settings', existing[0]['id'], {'setting_value': value})
                    else:
                        supabase_insert('site_settings', {'setting_key': key, 'setting_value': value})
                except Exception as e:
                    print(f"Error updating {key}: {e}")
        
        return redirect_with_toast('admin.dashboard', 'Site settings saved successfully!', 'success')
    
    current_settings = get_site_settings()
    return render_template('admin/settings.html', settings=current_settings, error=error)

# ==================== EMAIL TEST ====================
@admin_bp.route('/activity')
@role_required('admin')
def activity_log():
    set_up = True
    try:
        rows = supabase_get('activity_log', {'order': 'created_at.desc', 'limit': '200'})
    except Exception:
        rows, set_up = [], False
    malawi = timezone(timedelta(hours=2))
    today = datetime.now(malawi).date()
    for row in rows:
        try:
            moment = datetime.fromisoformat(str(row.get('created_at')).replace('Z', '+00:00')).astimezone(malawi)
            day = 'Today' if moment.date() == today else 'Yesterday' if moment.date() == today - timedelta(days=1) else moment.strftime('%d %b %Y')
            row['when'] = f"{day}, {moment.strftime('%H:%M')}"
        except ValueError:
            row['when'] = str(row.get('created_at') or '')[:16]
    return render_template('admin/activity.html', rows=rows, set_up=set_up,
                           setup_sql=open(os.path.join(os.path.dirname(__file__), 'supabase', 'activity_log.sql')).read())


@admin_bp.route('/leadership-pages', methods=['GET', 'POST'])
@role_required('admin', 'leadership')
def leadership_pages():
    from leadership_data import LEVELS, LEVEL_SETTING, edits_from_form, merged_levels
    if request.method == 'POST':
        slug = request.form.get('slug')
        if slug not in {level['slug'] for level in LEVELS}:
            return redirect_with_toast('admin.leadership_pages', 'That page was not found.', 'error')
        key = LEVEL_SETTING + slug
        value = '' if request.form.get('action') == 'reset' else json.dumps(edits_from_form(request.form))
        existing = supabase_get('site_settings', {'setting_key': f'eq.{key}'})
        if existing:
            supabase_update('site_settings', existing[0]['id'], {'setting_value': value})
        elif value:
            supabase_insert('site_settings', {'setting_key': key, 'setting_value': value})
        name = next(level['name'] for level in LEVELS if level['slug'] == slug)
        return redirect_with_toast('admin.leadership_pages',
                                   f'{name} page reset to its original wording.' if not value else f'{name} page saved.', 'success')
    return render_template('admin/leadership_pages.html', levels=merged_levels(get_site_settings()),
                           edited={level['slug'] for level in LEVELS if (get_site_settings().get(LEVEL_SETTING + level['slug']) or '').strip()})


@admin_bp.route('/email-test', methods=['GET', 'POST'])
@role_required('admin')
def email_test():
    ok, lines = None, []
    if request.method == 'POST':
        from brevo_client import check_email_setup
        ok, lines = check_email_setup(request.form.get('email', '').strip())
    return render_template('admin/email-test.html', ok=ok, lines=lines)

# ==================== PRAYER RHYTHMS ====================
@admin_bp.route('/prayer-rhythms', methods=['GET', 'POST'])
@role_required('admin')
def manage_prayer_rhythms():
    if request.method == 'POST':
        supabase_insert('prayer_rhythms', {
            'title': request.form.get('title'),
            'description': request.form.get('description'),
            'icon': request.form.get('icon', 'fa-pray'),
            'schedule': request.form.get('schedule'),
            'display_order': int(request.form.get('display_order', 0))
        })
        return redirect_with_toast('admin.dashboard', 'Prayer rhythm added successfully!', 'success')
    
    rhythms = supabase_get('prayer_rhythms', {'order': 'display_order.asc'})
    return render_template('admin/prayer-rhythms.html', rhythms=rhythms)

@admin_bp.route('/prayer-rhythms/<int:id>/delete', methods=['POST'])
@role_required('admin')
def delete_prayer_rhythm(id):
    supabase_delete('prayer_rhythms', id)
    return redirect_with_toast('admin.dashboard', 'Prayer rhythm deleted successfully.', 'success')

# ==================== FAMILY GROUPS ====================
@admin_bp.route('/family-groups', methods=['GET', 'POST'])
@role_required('admin')
def manage_family_groups():
    message = None
    if request.method == 'POST':
        photo_url = ''
        photo_file = request.files.get('photo')
        if photo_file and photo_file.filename:
            try:
                result = upload_image(photo_file, folder='generation/family-groups')
                photo_url = result['url']
            except Exception as e:
                flash(f'Photo upload failed: {str(e)}', 'error')
        
        supabase_insert('family_groups', {
            'name': request.form.get('name'),
            'city': request.form.get('city'),
            'leader': request.form.get('leader'),
            'meeting_time': request.form.get('meeting_time'),
            'description': request.form.get('description'),
            'contact_email': request.form.get('contact_email'),
            'meeting_location': request.form.get('meeting_location'),
            'location_map_url': request.form.get('location_map_url'),
            'what_to_expect': request.form.get('what_to_expect'),
            'leader_bio': request.form.get('leader_bio'),
            'leader_phone': request.form.get('leader_phone'),
            'leader_user_id': request.form.get('leader_user_id') or None,
            'photo_url': photo_url
        })
        flash('Family group added!', 'success')
        return redirect(url_for('admin.manage_family_groups'))
    
    groups = supabase_get('family_groups', {'order': 'city.asc'})
    users = supabase_get('admin_users', {'is_active': 'eq.true', 'select': 'id,username,display_name,role,roles,department,is_active', 'order': 'display_name.asc'})
    return render_template('admin/family-groups-manage.html', groups=groups, users=users)

@admin_bp.route('/family-groups/<int:id>/delete', methods=['POST'])
@role_required('admin')
def delete_family_group(id):
    supabase_delete('family_groups', id)
    return redirect_with_toast('admin.dashboard', 'Family group deleted successfully.', 'success')

# ==================== MARKETPLACE ====================

@admin_bp.route('/marketplace', methods=['GET', 'POST'])
@role_required('admin')
def manage_marketplace():
    if request.method == 'POST':
        item_id = request.form.get('item_id')
        image_url = request.form.get('existing_image_url') or ''
        
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            try:
                result = upload_image(image_file, folder='generation/marketplace')
                image_url = result['url']
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Upload failed: {str(e)}', 'error')
        
        data = {
            'title': request.form.get('title'),
            'category': request.form.get('category'),
            'description': request.form.get('description'),
            'price': request.form.get('price'),
            'seller_name': request.form.get('seller_name'),
            'seller_contact': request.form.get('seller_contact'),
            'image_url': image_url
        }
        
        if item_id:
            supabase_update('marketplace_items', int(item_id), data)
            return redirect_with_toast('admin.dashboard', 'Marketplace item updated!', 'success')
        else:
            supabase_insert('marketplace_items', data)
            return redirect_with_toast('admin.dashboard', 'Marketplace item added!', 'success')
    
    items = supabase_get('marketplace_items', {'order': 'created_at.desc'})
    return render_template('admin/marketplace-manage.html', items=items)

# ==================== GROUP PHOTO ====================

# ==================== GROUP PHOTO ====================

@admin_bp.route('/family-groups/<int:group_id>/upload-photo', methods=['POST'])
@group_leader_required
def upload_group_photo(group_id):
    photo = request.files.get('photo')
    if photo and photo.filename:
        try:
            result = upload_image(photo, folder=f'generation/groups/{group_id}')
            supabase_update('family_groups', group_id, {'photo_url': result['url']})
            flash('Group photo uploaded!', 'success')
        except Exception as e:
            flash(f'Upload failed: {str(e)}', 'error')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))


@admin_bp.route('/family-groups/<int:group_id>/remove-photo', methods=['POST'])
@group_leader_required
def remove_group_photo(group_id):
    supabase_update('family_groups', group_id, {'photo_url': None})
    flash('Group photo removed.', 'success')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))


@admin_bp.route('/marketplace/<int:id>/edit')
@role_required('admin')
def edit_marketplace(id):
    item = blank_nulls(supabase_get_one('marketplace_items', id))
    items = supabase_get('marketplace_items', {'order': 'created_at.desc'})
    return render_template('admin/marketplace-manage.html', items=items, edit_item=item)

@admin_bp.route('/marketplace/<int:id>/delete', methods=['POST'])
@role_required('admin')
def delete_marketplace_item(id):
    supabase_delete('marketplace_items', id)
    return redirect_with_toast('admin.dashboard', 'Marketplace item deleted.', 'success')

# ==================== RETREATS ====================
@admin_bp.route('/retreats', methods=['GET', 'POST'])
@role_required('admin')
def manage_retreats():
    if request.method == 'POST':
        image_url = ''
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            try:
                result = upload_image(image_file, folder='generation/retreats')
                image_url = result['url']
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Upload failed: {str(e)}', 'error')
        
        title = request.form.get('title', '').strip()
        start_date = request.form.get('start_date') or None
        end_date = request.form.get('end_date') or None
        if not title or not start_date:
            return redirect_with_toast('admin.manage_retreats', 'A title and start date are required.', 'error')
        if end_date and end_date < start_date:
            return redirect_with_toast('admin.manage_retreats', 'The end date cannot be before the start date.', 'error')

        today = datetime.now(timezone(timedelta(hours=2))).date().isoformat()
        supabase_insert('retreats', {
            'title': title,
            'description': request.form.get('description', '').strip(),
            'location': request.form.get('location', '').strip(),
            'start_date': start_date,
            'end_date': end_date,
            'image_url': image_url,
            'is_upcoming': start_date >= today
        })
        return redirect_with_toast('admin.manage_retreats', 'Retreat added successfully!', 'success')

    retreats = supabase_get('retreats', {'order': 'start_date.desc'})
    today = datetime.now(timezone(timedelta(hours=2))).date().isoformat()
    return render_template('admin/retreats-manage.html', retreats=retreats, today=today)

@admin_bp.route('/retreats/<int:retreat_id>/edit', methods=['GET', 'POST'])
@role_required('admin')
def edit_retreat(retreat_id):
    retreat = supabase_get_one('retreats', retreat_id)
    if not retreat:
        abort(404)
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        start_date = request.form.get('start_date') or None
        end_date = request.form.get('end_date') or None
        if not title or not start_date:
            return redirect_with_toast('admin.edit_retreat', 'A title and start date are required.', 'error', retreat_id=retreat_id)
        if end_date and end_date < start_date:
            return redirect_with_toast('admin.edit_retreat', 'The end date cannot be before the start date.', 'error', retreat_id=retreat_id)

        image_url = request.form.get('existing_image_url') or retreat.get('image_url') or ''
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            try:
                result = upload_image(image_file, folder='generation/retreats')
                image_url = result['url']
            except Exception as error:
                return redirect_with_toast('admin.edit_retreat', f'Image upload failed: {str(error)}', 'error', retreat_id=retreat_id)

        today = datetime.now(timezone(timedelta(hours=2))).date().isoformat()
        supabase_update('retreats', retreat_id, {
            'title': title,
            'description': request.form.get('description', '').strip(),
            'location': request.form.get('location', '').strip(),
            'start_date': start_date,
            'end_date': end_date,
            'image_url': image_url,
            'is_upcoming': start_date >= today
        })
        return redirect_with_toast('admin.manage_retreats', 'Retreat updated successfully.', 'success')

    retreats = supabase_get('retreats', {'order': 'start_date.desc'})
    today = datetime.now(timezone(timedelta(hours=2))).date().isoformat()
    return render_template('admin/retreats-manage.html', retreats=retreats, today=today, edit_retreat=retreat)


@admin_bp.route('/retreats/<int:id>/delete', methods=['POST'])
@role_required('admin')
def delete_retreat(id):
    supabase_delete('retreats', id)
    return redirect_with_toast('admin.manage_retreats', 'Retreat deleted.', 'success')

@admin_bp.route('/retreats/<int:retreat_id>/registrations.csv')
@role_required('admin')
def export_retreat_registrations(retreat_id):
    retreat = supabase_get_one('retreats', retreat_id)
    if not retreat:
        abort(404)
    registrations = supabase_get('retreat_registrations', {
        'retreat_id': f'eq.{retreat_id}', 'order': 'created_at.asc'
    })
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Name', 'Email', 'Phone', 'Attendee type', 'Family group', 'Status', 'Registered at'])
    for item in registrations:
        values = [
            item.get('full_name'), item.get('email'), item.get('phone'),
            item.get('attendee_type'), item.get('family_group'), item.get('status'),
            item.get('created_at')
        ]
        # Prevent spreadsheet formula execution when staff open the export.
        writer.writerow([
            ("'" + str(value) if str(value).startswith(('=', '+', '-', '@')) else value)
            if value is not None else ''
            for value in values
        ])
    filename = f"retreat-{retreat_id}-registrations.csv"
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'}
    )


@admin_bp.route('/retreats/<int:retreat_id>/registrations')
@role_required('admin')
def manage_retreat_registrations(retreat_id):
    retreat = supabase_get_one('retreats', retreat_id)
    if not retreat:
        abort(404)
    registrations = supabase_get('retreat_registrations', {
        'retreat_id': f'eq.{retreat_id}', 'order': 'created_at.desc'
    })
    counts = {
        status: sum(1 for item in registrations if item.get('status') == status)
        for status in ('pending', 'confirmed', 'cancelled', 'attended')
    }
    return render_template(
        'admin/retreat-registrations.html',
        retreat=retreat, registrations=registrations, counts=counts
    )


@admin_bp.route('/retreats/<int:retreat_id>/registrations/<int:registration_id>/status', methods=['POST'])
@role_required('admin')
def update_retreat_registration_status(retreat_id, registration_id):
    registration = supabase_get_one('retreat_registrations', registration_id)
    if not registration or int(registration.get('retreat_id', 0)) != retreat_id:
        abort(404)
    status = request.form.get('status', '').strip().lower()
    if status not in ('pending', 'confirmed', 'cancelled', 'attended'):
        return redirect_with_toast('admin.manage_retreat_registrations', 'Choose a valid registration status.', 'error', retreat_id=retreat_id)
    from datetime import datetime, timezone
    supabase_update('retreat_registrations', registration_id, {
        'status': status, 'updated_at': datetime.now(timezone.utc).isoformat()
    })
    return redirect_with_toast(
        'admin.manage_retreat_registrations',
        'Registration status updated.',
        'success',
        retreat_id=retreat_id
    )

# ==================== SERMONS (CRUD) ====================
@admin_bp.route('/sermons', methods=['GET', 'POST'])
@role_required('admin', 'sermons')
def manage_sermons():
    if request.method == 'POST':
        sermon_id = request.form.get('sermon_id')
        title = request.form.get('title')
        speaker = request.form.get('speaker')
        date = request.form.get('date') or None
        series = request.form.get('series')
        description = request.form.get('description')
        audio_url = request.form.get('audio_url') or ''
        
        audio_file = request.files.get('audio_file')
        if audio_file and audio_file.filename:
            try:
                result = upload_audio(audio_file, folder='generation/sermons')
                audio_url = result['url']
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Audio upload failed: {str(e)}', 'error')
        
        data = {
            'title': title,
            'speaker': speaker,
            'date': date,
            'series': series,
            'description': description,
            'audio_url': audio_url
        }
        
        if sermon_id:
            supabase_update('sermons', int(sermon_id), data)
            message = "Sermon updated!"
        else:
            supabase_insert('sermons', data)
            message = "Sermon added!"
            
            # Send notification for new sermons
            try:
                from brevo_client import send_new_sermon_notification
                send_new_sermon_notification(title, speaker or 'The Generation Family', audio_url, description or '')
            except Exception as e:
                print(f"Sermon notification failed: {e}")
        
        return redirect_with_toast('admin.dashboard', message, 'success')
    
    sermons = supabase_get('sermons', {'order': 'date.desc'})
    return render_template('admin/sermons.html', sermons=sermons)

@admin_bp.route('/sermons/<int:sermon_id>/delete', methods=['POST'])
@role_required('admin', 'sermons')
def delete_sermon(sermon_id):
    supabase_delete('sermons', sermon_id)
    return redirect_with_toast('admin.dashboard', 'Sermon deleted.', 'success')

# ==================== LEADERSHIP (CRUD) ====================
@admin_bp.route('/leadership', methods=['GET', 'POST'])
@role_required('admin', 'leadership')
def manage_leadership():
    if request.method == 'POST':
        leader_id = request.form.get('leader_id')
        name = request.form.get('name')
        title = request.form.get('title')
        bio = request.form.get('bio')
        display_order = request.form.get('display_order', 0)
        image_url = request.form.get('existing_image_url') or ''
        
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            try:
                result = upload_image(image_file, folder='generation/leadership')
                image_url = result['url']
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Upload failed: {str(e)}', 'error')
        
        data = {
            'name': name,
            'title': title,
            'bio': bio,
            'display_order': int(display_order),
            'image_url': image_url
        }
        
        if leader_id:
            supabase_update('leadership', int(leader_id), data)
            return redirect_with_toast('admin.dashboard', 'Leader updated!', 'success')
        else:
            supabase_insert('leadership', data)
            return redirect_with_toast('admin.dashboard', 'Leader added!', 'success')
    
    leaders = supabase_get('leadership', {'order': 'display_order.asc'})
    return render_template('admin/leadership.html', leaders=leaders)

@admin_bp.route('/leadership/<int:leader_id>/delete', methods=['POST'])
@role_required('admin', 'leadership')
def delete_leader(leader_id):
    supabase_delete('leadership', leader_id)
    return redirect_with_toast('admin.dashboard', 'Leader removed.', 'success')

# ==================== MINISTRIES (CRUD) ====================
@admin_bp.route('/ministries', methods=['GET', 'POST'])
@role_required('admin', 'ministries')
def manage_ministries():
    if request.method == 'POST':
        ministry_id = request.form.get('ministry_id')
        name = request.form.get('name')
        description = request.form.get('description')
        icon = request.form.get('icon', 'fa-church')
        slug = request.form.get('slug')
        display_order = request.form.get('display_order', 0)
        image_url = request.form.get('existing_image_url') or ''
        
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            try:
                result = upload_image(image_file, folder='generation/ministries')
                image_url = result['url']
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Upload failed: {str(e)}', 'error')
        
        data = {
            'name': name,
            'description': description,
            'icon': icon,
            'slug': slug,
            'display_order': int(display_order),
            'image_url': image_url
        }
        
        if ministry_id:
            supabase_update('ministries', int(ministry_id), data)
            return redirect_with_toast('admin.dashboard', 'Ministry updated!', 'success')
        else:
            supabase_insert('ministries', data)
            return redirect_with_toast('admin.dashboard', 'Ministry added!', 'success')
    
    ministries = supabase_get('ministries', {'order': 'display_order.asc'})
    return render_template('admin/ministries.html', ministries=ministries)

@admin_bp.route('/ministries/<int:ministry_id>/delete', methods=['POST'])
@role_required('admin', 'ministries')
def delete_ministry(ministry_id):
    supabase_delete('ministries', ministry_id)
    return redirect_with_toast('admin.dashboard', 'Ministry deleted.', 'success')

# ==================== TESTIMONIALS (CRUD) ====================
@admin_bp.route('/testimonials', methods=['GET', 'POST'])
@role_required('admin', 'testimonials')
def manage_testimonials():
    if request.method == 'POST':
        testimonial_id = request.form.get('testimonial_id')
        name = request.form.get('name')
        quote = request.form.get('quote')
        image_url = request.form.get('existing_image_url') or ''
        
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            try:
                result = upload_image(image_file, folder='generation/testimonials')
                image_url = result['url']
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Upload failed: {str(e)}', 'error')
        
        data = {
            'name': name,
            'quote': quote,
            'image_url': image_url,
            'is_approved': True
        }
        
        if testimonial_id:
            supabase_update('testimonials', int(testimonial_id), data)
            return redirect_with_toast('admin.dashboard', 'Testimonial updated!', 'success')
        else:
            supabase_insert('testimonials', data)
            return redirect_with_toast('admin.dashboard', 'Testimonial added!', 'success')
    
    testimonials = supabase_get('testimonials', {'order': 'created_at.desc'})
    return render_template('admin/testimonials.html', testimonials=testimonials)

@admin_bp.route('/testimonials/<int:id>/delete', methods=['POST'])
@role_required('admin', 'testimonials')
def delete_testimonial(id):
    supabase_delete('testimonials', id)
    return redirect_with_toast('admin.dashboard', 'Testimonial deleted.', 'success')

# ==================== EVENTS (CRUD) ====================
@admin_bp.app_template_global()
def event_parts(event):
    """Text, button label and link of a stored event, for the admin form and list."""
    return event_links.with_link(event or {})


@admin_bp.route('/events', methods=['GET', 'POST'])
@role_required('admin', 'events')
def manage_events():
    if request.method == 'POST':
        event_id = request.form.get('event_id')
        title = request.form.get('title')
        event_date = request.form.get('event_date') or None
        event_time = request.form.get('event_time') or None
        location = request.form.get('location')
        try:
            link_url = event_links.clean_url(request.form.get('link_url'))
        except ValueError as error:
            return redirect_with_toast('admin.manage_events', str(error), 'error')
        description = event_links.join(request.form.get('description'), request.form.get('link_label'), link_url)
        image_url = request.form.get('existing_image_url') or ''
        
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            try:
                result = upload_image(image_file, folder='generation/events')
                image_url = result['url']
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Upload failed: {str(e)}', 'error')
        
        data = {
            'title': title,
            'event_date': event_date,
            'event_time': event_time,
            'location': location,
            'description': description,
            'image_url': image_url
        }
        
        if event_id:
            supabase_update('events', int(event_id), data)
            return redirect_with_toast('admin.dashboard', 'Event updated!', 'success')
        else:
            supabase_insert('events', data)
            return redirect_with_toast('admin.dashboard', 'Event added!', 'success')
    
    events = supabase_get('events', {'order': 'event_date.asc'})
    return render_template('admin/events.html', events=events)

@admin_bp.route('/events/<int:event_id>/delete', methods=['POST'])
@role_required('admin', 'events')
def delete_event(event_id):
    supabase_delete('events', event_id)
    return redirect_with_toast('admin.dashboard', 'Event deleted.', 'success')

# ==================== BLOG POSTS (CRUD) ====================
@admin_bp.route('/blog', methods=['GET', 'POST'])
@role_required('admin', 'blog')
def manage_blog():
    if request.method == 'POST':
        post_id = request.form.get('post_id')
        title = request.form.get('title')
        slug = request.form.get('slug') or title.lower().replace(' ', '-')
        excerpt = request.form.get('excerpt')
        content = request.form.get('content')
        category = request.form.get('category', 'General')
        from_news = request.form.get('kind') == 'news'
        published = request.form.get('published') == 'on'
        image_url = request.form.get('existing_image_url') or ''
        
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            try:
                result = upload_image(image_file, folder='generation/blog')
                image_url = result['url']
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Upload failed: {str(e)}', 'error')
        
        data = {
            'title': title,
            'slug': slug,
            'excerpt': excerpt,
            'content': content,
            'category': category,
            'published': published,
            'image_url': image_url
        }
        
        if post_id:
            supabase_update('blog_posts', int(post_id), data)
            what = 'News' if from_news else 'Blog post'
            return redirect_with_toast('admin.manage_news' if from_news else 'admin.dashboard',
                                       f'{what} updated.' if published else f'{what} saved as a draft. Tick Published to show it on the site.', 'success' if published else 'info')
        else:
            supabase_insert('blog_posts', data)
            what = 'News' if from_news else 'Blog post'
            return redirect_with_toast('admin.manage_news' if from_news else 'admin.dashboard',
                                       f'{what} published.' if published else f'{what} saved as a draft. Tick Published to show it on the site.', 'success' if published else 'info')
    
    posts = [p for p in supabase_get('blog_posts', {'order': 'created_at.desc'}) if not is_news_post(p)]
    return render_template('admin/blog.html', posts=posts, kind='blog')


def is_news_post(post):
    return (post.get('category') or '').lower() in ('news', 'announcement')


@admin_bp.route('/news')
@role_required('admin', 'blog')
def manage_news():
    posts = [p for p in supabase_get('blog_posts', {'order': 'created_at.desc'}) if is_news_post(p)]
    return render_template('admin/blog.html', posts=posts, kind='news')

@admin_bp.route('/blog/<int:post_id>/publish', methods=['POST'])
@role_required('admin', 'blog')
def publish_blog(post_id):
    post = supabase_get_one('blog_posts', post_id) or {}
    supabase_update('blog_posts', post_id, {'published': True})
    back = 'admin.manage_news' if is_news_post(post) else 'admin.manage_blog'
    return redirect_with_toast(back, 'Published. It is now visible on the site.', 'success')

@admin_bp.route('/blog/<int:post_id>/delete', methods=['POST'])
@role_required('admin', 'blog')
def delete_blog(post_id):
    supabase_delete('blog_posts', post_id)
    return redirect_with_toast('admin.dashboard', 'Blog post deleted.', 'success')

# ==================== NEWSLETTER ====================
@admin_bp.route('/newsletter', methods=['GET', 'POST'])
@role_required('admin')
def newsletter():
    if request.method == 'POST':
        subject = request.form.get('subject')
        content = request.form.get('content')
        
        if subject and content:
            try:
                from brevo_client import send_newsletter_to_all
                signer = URLSafeSerializer(current_app.secret_key, salt='unsubscribe')
                result = send_newsletter_to_all(
                    subject, content,
                    lambda email: url_for('unsubscribe', token=signer.dumps(email), _external=True, _scheme='https'))
                if result:
                    return redirect_with_toast('admin.dashboard', 'Newsletter sent to all subscribers!', 'success')
                else:
                    return redirect_with_toast('admin.dashboard', 'Not sent. Run the email test under Settings to see why.', 'error')
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Error: {str(e)}', 'error')
        else:
            return redirect_with_toast('admin.dashboard', 'Subject and content are required.', 'error')
    
    return render_template('admin/newsletter.html')

# ==================== CONTACT SUBMISSIONS ====================
@admin_bp.route('/messages')
@role_required('admin')
def messages():
    submissions = supabase_get('contact_submissions', {'order': 'created_at.desc'})
    return render_template('admin/messages.html', submissions=submissions)

@admin_bp.route('/messages/<int:id>/read', methods=['POST'])
@role_required('admin')
def mark_read(id):
    supabase_update('contact_submissions', id, {'is_read': True})
    return redirect_with_toast('admin.dashboard', 'Message marked as read.', 'success')

@admin_bp.route('/messages/<int:id>/delete', methods=['POST'])
@role_required('admin')
def delete_message(id):
    supabase_delete('contact_submissions', id)
    return redirect_with_toast('admin.dashboard', 'Message deleted.', 'success')

# ==================== HERO IMAGES ====================
@admin_bp.route('/hero', methods=['GET', 'POST'])
@role_required('admin')
def manage_hero():
    if request.method == 'POST':
        image_file = request.files.get('hero_image')
        if not image_file or not image_file.filename:
            return redirect_with_toast('admin.manage_hero', 'Please select an image.', 'error')
        if not (image_file.mimetype or '').startswith('image/'):
            return redirect_with_toast('admin.manage_hero', 'Please upload a valid image file.', 'error')

        uploaded = None
        try:
            uploaded = upload_image(image_file, folder='generation/hero')
            supabase_insert('hero_images', {
                'image_url': uploaded['url'],
                'public_id': uploaded['public_id'],
                'is_active': True
            })
            return redirect_with_toast('admin.manage_hero', 'Hero image added successfully!', 'success')
        except Exception as e:
            if uploaded and uploaded.get('public_id'):
                try:
                    delete_upload(uploaded['public_id'])
                except Exception as cleanup_error:
                    print(f"Hero upload rollback failed for {uploaded['public_id']}: {cleanup_error}")
            print(f"Hero image upload failed: {e}")
            return redirect_with_toast('admin.manage_hero', f'Upload failed: {str(e)}', 'error')

    try:
        hero_images = supabase_get('hero_images', {'order': 'created_at.desc'})
    except Exception as e:
        print(f"Could not load hero images: {e}")
        return redirect_with_toast('admin.dashboard', 'Could not load hero images. Please try again.', 'error')
    return render_template('admin/hero.html', hero_images=hero_images)


@admin_bp.route('/hero/<int:id>/delete', methods=['POST'])
@role_required('admin')
def delete_hero_image(id):
    try:
        image = supabase_get_one('hero_images', id)
        if not image:
            return redirect_with_toast('admin.manage_hero', 'That hero image could not be found.', 'error')

        supabase_delete('hero_images', id)
        public_id = image.get('public_id')
        if public_id:
            try:
                if not delete_upload(public_id):
                    print(f"Cloudinary did not confirm deletion for hero image {public_id}.")
                    return redirect_with_toast('admin.manage_hero', 'Image removed from the website, but Cloudinary did not confirm file deletion.', 'error')
            except Exception as cleanup_error:
                print(f"Cloudinary hero image cleanup failed for {public_id}: {cleanup_error}")
                return redirect_with_toast('admin.manage_hero', 'Image removed from the website, but Cloudinary cleanup failed. Check the Cloudinary console.', 'error')

        return redirect_with_toast('admin.manage_hero', 'Hero image deleted successfully.', 'success')
    except Exception as e:
        print(f"Hero image deletion failed for id {id}: {e}")
        return redirect_with_toast('admin.manage_hero', f'Delete failed: {str(e)}', 'error')


# ==================== CREATIVES MANAGEMENT ====================
@admin_bp.route('/creatives', methods=['GET', 'POST'])
@role_required('admin', 'creatives')
def manage_creatives():
    if request.method == 'POST':
        section = request.form.get('section')
        title = request.form.get('title')
        description = request.form.get('description')
        content_url = request.form.get('content_url') or ''
        
        upload_file = request.files.get('content_file')
        if upload_file and upload_file.filename:
            try:
                result = upload_image(upload_file, folder=f'generation/creatives/{section}')
                content_url = result['url']
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Upload failed: {str(e)}', 'error')
        
        supabase_insert('creatives', {
            'section': section,
            'title': title,
            'description': description,
            'content_url': content_url
        })
        return redirect_with_toast('admin.dashboard', 'Creative content added!', 'success')
    
    creatives = supabase_get('creatives', {'order': 'created_at.desc'})
    return render_template('admin/creatives.html', creatives=creatives)

@admin_bp.route('/creatives/<int:id>/delete', methods=['POST'])
@role_required('admin', 'creatives')
def delete_creative(id):
    supabase_delete('creatives', id)
    return redirect_with_toast('admin.dashboard', 'Creative content deleted.', 'success')

# ==================== SECTION IMAGES ====================
# ==================== SECTION IMAGES ====================
@admin_bp.route('/section-images', methods=['GET', 'POST'])
@role_required('admin')
def manage_section_images():
    if request.method == 'POST':
        section = request.form.get('section')
        image_file = request.files.get('image')
        
        if not section:
            return redirect_with_toast('admin.dashboard', 'Section name is required.', 'error')
        
        if not image_file or not image_file.filename:
            return redirect_with_toast('admin.dashboard', 'Please select an image file.', 'error')
        
        try:
            result = upload_image(image_file, folder='generation/sections')
            image_url = result['url']
            
            existing = supabase_get('section_images', {'section_name': f'eq.{section}'})
            if existing:
                supabase_update('section_images', existing[0]['id'], {'image_url': image_url})
                message = f'Image for "{section}" updated successfully!'
            else:
                supabase_insert('section_images', {'section_name': section, 'image_url': image_url})
                message = f'Image for "{section}" added successfully!'
            
            return redirect_with_toast('admin.dashboard', message, 'success')
            
        except ValueError as e:
            return redirect_with_toast('admin.dashboard', f'Invalid file: {str(e)}', 'error')
        except Exception as e:
            return redirect_with_toast('admin.dashboard', f'Upload failed: {str(e)}', 'error')
    
    # GET request - show the form page
    images = supabase_get('section_images')
    return render_template('admin/section-images.html', images=images)

@admin_bp.route('/section-images/<int:id>/delete', methods=['POST'])
@role_required('admin')
def delete_section_image(id):
    try:
        supabase_delete('section_images', id)
        return redirect_with_toast('admin.dashboard', 'Section image deleted successfully.', 'success')
    except Exception as e:
        return redirect_with_toast('admin.dashboard', f'Delete failed: {str(e)}', 'error')
    
@admin_bp.route('/testimonials/<int:id>/edit')
@role_required('admin', 'testimonials')
def edit_testimonial(id):
    testimonial = blank_nulls(supabase_get_one('testimonials', id))
    testimonials = supabase_get('testimonials', {'order': 'created_at.desc'})
    return render_template('admin/testimonials.html', testimonials=testimonials, edit_testimonial=testimonial)

# ==================== MINISTRY CONTENT EDITOR ====================
# ==================== MINISTRY POSTS ====================

@admin_bp.route('/ministry-content/<slug>', methods=['GET', 'POST'])
@role_required('admin', 'ministries')
def manage_ministry_content(slug):
    ministries = supabase_get('ministries', {'slug': f'eq.{slug}'})
    ministry = ministries[0] if ministries else None
    
    if not ministry:
        return redirect_with_toast('admin.dashboard', 'Ministry not found.', 'error')
    
    posts = supabase_get('ministry_posts', {'ministry_slug': f'eq.{slug}', 'order': 'display_order.asc'})
    attachments = supabase_get('ministry_attachments', {'ministry_slug': f'eq.{slug}', 'order': 'created_at.desc'})
    
    if request.method == 'POST':
        title = request.form.get('title')
        content = request.form.get('content')
        post_type = request.form.get('post_type', 'content')
        
        supabase_insert('ministry_posts', {
            'ministry_slug': slug,
            'title': title,
            'content': content,
            'post_type': post_type,
            'display_order': 0
        })
        return redirect_with_toast('admin.manage_ministry_content', 'Post added!', 'success', slug=slug)
    
    return render_template('admin/ministry-content.html', 
                         ministry=ministry, 
                         posts=posts,
                         attachments=attachments)


@admin_bp.route('/ministry-content/<slug>/add-post', methods=['POST'])
@role_required('admin', 'ministries')
def add_ministry_post(slug):
    title = request.form.get('title')
    content = request.form.get('content')
    post_type = request.form.get('post_type', 'content')
    
    # Handle file upload
    file_url = ''
    file_name = request.form.get('file_display_name', '')
    file_type = ''
    
    attached_file = request.files.get('attached_file')
    if attached_file and attached_file.filename:
        try:
            # Determine file type
            ext = attached_file.filename.rsplit('.', 1)[-1].lower() if '.' in attached_file.filename else ''
            
            if ext in ['mp3', 'wav', 'm4a', 'aac']:
                result = upload_audio(attached_file, folder=f'generation/ministries/{slug}/posts')
                file_type = 'audio'
            else:
                result = upload_image(attached_file, folder=f'generation/ministries/{slug}/posts')
                file_type = 'pdf' if ext == 'pdf' else ('image' if ext in ['jpg','jpeg','png','gif','webp'] else 'document')
            
            file_url = result['url']
            if not file_name:
                file_name = attached_file.filename
        except Exception as e:
            return redirect_with_toast('admin.manage_ministry_content', f'File upload failed: {str(e)}', 'error', slug=slug)
    
    supabase_insert('ministry_posts', {
        'ministry_slug': slug,
        'title': title,
        'content': content,
        'post_type': post_type,
        'file_url': file_url,
        'file_name': file_name,
        'file_type': file_type
    })
    
    return redirect_with_toast('admin.manage_ministry_content', f'Post "{title}" added!', 'success', slug=slug)

@admin_bp.route('/ministry-posts/<int:post_id>/delete', methods=['POST'])
@role_required('admin', 'ministries')
def delete_ministry_post(post_id):
    post = supabase_get_one('ministry_posts', post_id)
    if post:
        slug = post['ministry_slug']
        supabase_delete('ministry_posts', post_id)
        return redirect_with_toast('admin.manage_ministry_content', 'Post deleted.', 'success', slug=slug)
    return redirect_with_toast('admin.dashboard', 'Post not found.', 'error')
    
@admin_bp.route('/upload-image', methods=['POST'])
@login_required
def upload_image_endpoint():
    file = request.files.get('file')
    if file and file.filename:
        try:
            result = upload_image(file, folder='generation/content')
            return jsonify({'location': result['url']})
        except Exception as e:
            return jsonify({'error': str(e)}), 400
    return jsonify({'error': 'No file'}), 400

@admin_bp.route('/ministry-content/<slug>/upload-file', methods=['POST'])
@role_required('admin', 'ministries')
def upload_ministry_file(slug):
    file = request.files.get('file')
    file_name = request.form.get('file_name', 'File')
    
    if file and file.filename:
        try:
            # Determine file type
            ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
            if ext in ['mp3', 'wav', 'm4a', 'aac']:
                result = upload_audio(file, folder=f'generation/ministries/{slug}')
                file_type = 'audio'
            elif ext in ['pdf']:
                result = upload_image(file, folder=f'generation/ministries/{slug}')
                file_type = 'pdf'
            elif ext in ['doc', 'docx']:
                result = upload_image(file, folder=f'generation/ministries/{slug}')
                file_type = 'document'
            else:
                result = upload_image(file, folder=f'generation/ministries/{slug}')
                file_type = 'image' if ext in ['jpg', 'jpeg', 'png', 'gif', 'webp'] else 'other'
            
            supabase_insert('ministry_attachments', {
                'ministry_slug': slug,
                'file_name': file_name,
                'file_url': result['url'],
                'file_type': file_type
            })
            flash('File uploaded!', 'success')
        except Exception as e:
            flash(f'Upload failed: {str(e)}', 'error')
    
    return redirect(url_for('admin.manage_ministry_content', slug=slug))

@admin_bp.route('/ministry-content/<slug>/delete-file/<int:file_id>', methods=['POST'])
@role_required('admin', 'ministries')
def delete_ministry_file(slug, file_id):
    supabase_delete('ministry_attachments', file_id)
    flash('File removed.', 'success')
    return redirect(url_for('admin.manage_ministry_content', slug=slug))

# ==================== STORY SECTIONS ====================
@admin_bp.route('/story-sections', methods=['GET', 'POST'])
@role_required('admin')
def manage_story():
    if request.method == 'POST':
        title = request.form.get('title')
        content = request.form.get('content')
        display_order = request.form.get('display_order', 0)
        supabase_insert('story_sections', {
            'title': title,
            'content': content,
            'display_order': int(display_order)
        })
        return redirect_with_toast('admin.dashboard', 'Story section added!', 'success')
    
    sections = supabase_get('story_sections', {'order': 'display_order.asc'})
    return render_template('admin/story-sections.html', sections=sections)

@admin_bp.route('/story-sections/<int:id>/delete', methods=['POST'])
@role_required('admin')
def delete_story(id):
    supabase_delete('story_sections', id)
    return redirect_with_toast('admin.dashboard', 'Story section deleted.', 'success')

# ==================== GIVING INFO ====================
@admin_bp.route('/giving-info', methods=['GET', 'POST'])
@role_required('admin')
def manage_giving():
    if request.method == 'POST':
        method = request.form.get('method')
        details = request.form.get('details')
        icon = request.form.get('icon', 'fa-hand-holding-heart')
        display_order = request.form.get('display_order', 0)
        supabase_insert('giving_info', {
            'method': method,
            'details': details,
            'icon': icon,
            'display_order': int(display_order)
        })
        return redirect_with_toast('admin.dashboard', 'Giving method added!', 'success')
    
    methods = supabase_get('giving_info', {'order': 'display_order.asc'})
    return render_template('admin/giving-info.html', methods=methods)

@admin_bp.route('/giving-info/<int:id>/delete', methods=['POST'])
@role_required('admin')
def delete_giving(id):
    supabase_delete('giving_info', id)
    return redirect_with_toast('admin.dashboard', 'Giving method deleted.', 'success')

# ==================== FAQS ====================
@admin_bp.route('/faqs-manage', methods=['GET', 'POST'])
@role_required('admin')
def manage_faqs():
    if request.method == 'POST':
        question = request.form.get('question')
        answer = request.form.get('answer')
        display_order = request.form.get('display_order', 0)
        supabase_insert('faqs', {
            'question': question,
            'answer': answer,
            'display_order': int(display_order)
        })
        return redirect_with_toast('admin.dashboard', 'FAQ added!', 'success')
    
    faqs = supabase_get('faqs', {'order': 'display_order.asc'})
    return render_template('admin/faqs-manage.html', faqs=faqs)

@admin_bp.route('/faqs-manage/<int:id>/delete', methods=['POST'])
@role_required('admin')
def delete_faq(id):
    supabase_delete('faqs', id)
    return redirect_with_toast('admin.dashboard', 'FAQ deleted.', 'success')

# ==================== MEDIA MANAGEMENT ====================
@admin_bp.route('/media', methods=['GET', 'POST'])
@role_required('admin', 'media')
def manage_media():
    if request.method == 'POST':
        media_type = request.form.get('media_type')
        title = request.form.get('title')
        description = request.form.get('description')
        media_url = request.form.get('media_url') or ''
        
        upload_file = request.files.get('media_file')
        if upload_file and upload_file.filename:
            try:
                if media_type == 'audio':
                    result = upload_audio(upload_file, folder='generation/media/audio')
                else:
                    result = upload_image(upload_file, folder='generation/media/images')
                media_url = result['url']
            except Exception as e:
                return redirect_with_toast('admin.dashboard', f'Upload failed: {str(e)}', 'error')
        
        supabase_insert('media', {
            'media_type': media_type,
            'title': title,
            'description': description,
            'media_url': media_url
        })
        return redirect_with_toast('admin.dashboard', 'Media added!', 'success')
    
    media_items = supabase_get('media', {'order': 'created_at.desc'})
    return render_template('admin/media.html', media_items=media_items)

@admin_bp.route('/media/<int:id>/delete', methods=['POST'])
@role_required('admin', 'media')
def delete_media(id):
    supabase_delete('media', id)
    return redirect_with_toast('admin.dashboard', 'Media deleted.', 'success')

# ==================== USER MANAGEMENT ====================
@admin_bp.route('/users', methods=['GET', 'POST'])
@role_required('admin')
def manage_users():
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'add':
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            display_name = request.form.get('display_name', '').strip()
            department = request.form.get('department', '').strip()
            roles = request.form.getlist('roles')
            allowed_roles = {'admin', 'sermons', 'leadership', 'ministries', 'events', 'blog', 'testimonials', 'creatives', 'media', 'group_leader'}
            if not username or not display_name or len(password) < 12 or not roles or not set(roles).issubset(allowed_roles):
                return redirect_with_toast('admin.dashboard', 'Enter a username, display name, valid role and a password of at least 12 characters.', 'error')
            if supabase_get('admin_users', {'username': f'eq.{username}', 'select': 'id'}):
                return redirect_with_toast('admin.dashboard', 'That username is already in use.', 'error')
            roles_string = ','.join(roles) if roles else 'user'
            primary_role = roles[0] if roles else 'user'
            
            supabase_insert('admin_users', {
                'username': username,
                'password': hash_password(password),
                'display_name': display_name,
                'role': primary_role,
                'roles': roles_string,
                'department': department,
                'is_active': True
            })
            return redirect_with_toast('admin.dashboard', f'User {display_name} added!', 'success')
        
        elif action == 'toggle':
            user_id = request.form.get('user_id', type=int)
            user = supabase_get_one('admin_users', user_id) if user_id else None
            current_id = session.get('admin_user', {}).get('id')
            if user:
                user_roles = str(user.get('roles') or user.get('role') or '').replace('{', '').replace('}', '').split(',')
                is_admin_user = 'admin' in [role.strip() for role in user_roles]
                if user_id == int(current_id) and user.get('is_active'):
                    return redirect_with_toast('admin.dashboard', 'You cannot disable your own account.', 'error')
                if user.get('is_active') and is_admin_user:
                    active_admins = supabase_get('admin_users', {'is_active': 'eq.true', 'select': 'id,role,roles'}) or []
                    admin_count = sum(1 for row in active_admins if 'admin' in str(row.get('roles') or row.get('role') or '').replace('{', '').replace('}', '').split(','))
                    if admin_count <= 1:
                        return redirect_with_toast('admin.dashboard', 'The last active administrator cannot be disabled.', 'error')
                supabase_update('admin_users', user_id, {'is_active': not user['is_active']})
                status = 'disabled' if user['is_active'] else 'enabled'
                return redirect_with_toast('admin.dashboard', f'User {status}.', 'success')
        
        elif action == 'delete':
            user_id = request.form.get('user_id')
            current_user_id = session.get('admin_user', {}).get('id')
            user_id = request.form.get('user_id', type=int)
            
            if user_id and current_user_id and int(user_id) == int(current_user_id):
                return redirect_with_toast('admin.dashboard', 'You cannot delete your own account.', 'error')
            
            target = supabase_get_one('admin_users', user_id) if user_id else None
            if target:
                target_roles = [x.strip() for x in str(target.get('roles') or target.get('role') or '').replace('{', '').replace('}', '').split(',')]
                if target.get('is_active') and 'admin' in target_roles:
                    active_admins = supabase_get('admin_users', {'is_active': 'eq.true', 'select': 'id,role,roles'}) or []
                    admin_count = sum(1 for row in active_admins if 'admin' in str(row.get('roles') or row.get('role') or '').replace('{', '').replace('}', '').split(','))
                    if admin_count <= 1:
                        return redirect_with_toast('admin.dashboard', 'The last active administrator cannot be deleted.', 'error')
            if user_id:
                supabase_delete('admin_users', user_id)
                return redirect_with_toast('admin.dashboard', 'User removed.', 'success')
    
    users = supabase_get('admin_users', {'select': 'id,username,display_name,role,roles,department,is_active,created_at', 'order': 'created_at.asc'})
    return render_template('admin/users.html', users=users)

@admin_bp.route('/users/<int:user_id>/edit', methods=['POST'])
@role_required('admin')
def edit_user(user_id):
    password = request.form.get('password', '')
    if password and len(password) >= 12:
        supabase_update('admin_users', user_id, {'password': hash_password(password)})
        return redirect_with_toast('admin.dashboard', 'Password updated.', 'success')
    return redirect_with_toast('admin.dashboard', 'Use a password with at least 12 characters.', 'error')

# ==================== GROUP LEADER DASHBOARD ====================
@admin_bp.route('/family-groups/<int:group_id>/manage')
@login_required
def manage_single_group(group_id):
    user = session.get('admin_user', {})
    user_roles = user.get('roles', [])
    user_id = user.get('id')
    
    group = supabase_get_one('family_groups', group_id)
    if not group:
        flash('Group not found.', 'error')
        return redirect(url_for('admin.dashboard'))
    
    # Allow access if admin OR if user is assigned as this group's leader
    is_admin = 'admin' in user_roles
    is_group_leader = str(group.get('leader_user_id')) == str(user_id)
    
    if not is_admin and not is_group_leader:
        flash('You do not have access to this group.', 'error')
        return redirect(url_for('admin.dashboard'))
    
    announcements = supabase_get('group_announcements', {'group_id': f'eq.{group_id}', 'order': 'created_at.desc', 'limit': '10'})
    members = supabase_get('members', {'group_id': f'eq.{group_id}', 'is_active': 'eq.true'})
    
    # FIX: Get join requests - make sure we're getting all pending requests
    join_requests = supabase_get('group_join_requests', {'group_id': f'eq.{group_id}', 'is_contacted': 'eq.false', 'order': 'created_at.desc'})
    
    gallery = supabase_get('group_gallery', {'group_id': f'eq.{group_id}', 'order': 'uploaded_at.desc', 'limit': '12'})
    posts = supabase_get('group_posts', {'group_id': f'eq.{group_id}', 'order': 'created_at.desc', 'limit': '20'})
    
    marketplace_pending = supabase_get('marketplace_items', {
        'group_id': f'eq.{group_id}', 'approval_status': 'eq.pending',
        'order': 'created_at.desc'
    })

    return render_template('admin/group-manage.html', 
                         group=group,
                         announcements=announcements,
                         members=members,
                         join_requests=join_requests,
                         gallery=gallery,
                         posts=posts,
                         marketplace_pending_count=len(marketplace_pending))
    
    

# ==================== GROUP MARKETPLACE APPROVAL ====================
@admin_bp.route('/family-groups/<int:group_id>/marketplace')
@group_leader_required
def manage_group_marketplace(group_id):
    group = supabase_get_one('family_groups', group_id)
    if not group:
        abort(404)
    pending_items = supabase_get('marketplace_items', {
        'group_id': f'eq.{group_id}', 'approval_status': 'eq.pending',
        'order': 'created_at.desc'
    })
    return render_template(
        'admin/group-marketplace.html', group=group,
        pending_items=pending_items
    )


@admin_bp.route('/family-groups/<int:group_id>/marketplace/<int:item_id>/<decision>', methods=['POST'])
@group_leader_required
def decide_group_marketplace_item(group_id, item_id, decision):
    if decision not in ('approve', 'reject'):
        abort(404)
    item = supabase_get_one('marketplace_items', item_id)
    if not item or str(item.get('group_id')) != str(group_id) or item.get('approval_status') != 'pending':
        abort(404)

    approved = decision == 'approve'
    user_id = (session.get('admin_user') or {}).get('id')
    supabase_update('marketplace_items', item_id, {
        'approval_status': 'approved' if approved else 'rejected',
        'approved_by': str(user_id) if approved and user_id else None,
        'approved_at': datetime.now(timezone.utc).isoformat() if approved else None
    })
    flash('Listing approved and published.' if approved else 'Listing rejected.', 'success' if approved else 'info')
    return redirect(url_for('admin.manage_group_marketplace', group_id=group_id))


# ==================== GROUP POSTS ====================
@admin_bp.route('/family-groups/<int:group_id>/post', methods=['POST'])
@group_leader_required
def add_group_post(group_id):
    title = request.form.get('title')
    content = request.form.get('content')
    author_name = request.form.get('author_name', 'Group Leader')
    image_url = ''
    
    image_file = request.files.get('image')
    if image_file and image_file.filename:
        try:
            result = upload_image(image_file, folder=f'generation/groups/{group_id}/posts')
            image_url = result['url']
        except Exception:
            pass
    
    if title:
        supabase_insert('group_posts', {
            'group_id': group_id,
            'title': title,
            'content': content,
            'image_url': image_url,
            'author_name': author_name
        })
        flash('Post published!', 'success')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))

@admin_bp.route('/family-groups/<int:group_id>/post/<int:post_id>/delete', methods=['POST'])
@group_leader_required
def delete_group_post(group_id, post_id):
    in_group('group_posts', post_id, group_id)
    supabase_delete('group_posts', post_id)
    flash('Post removed.', 'success')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))

# ==================== GROUP ANNOUNCEMENTS ====================
@admin_bp.route('/family-groups/<int:group_id>/announcement', methods=['POST'])
@group_leader_required
def add_group_announcement(group_id):
    title = request.form.get('title')
    content = request.form.get('content')
    if title:
        supabase_insert('group_announcements', {
            'group_id': group_id,
            'title': title,
            'content': content
        })
        flash('Announcement posted!', 'success')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))

@admin_bp.route('/family-groups/<int:group_id>/announcement/<int:ann_id>/delete', methods=['POST'])
@group_leader_required
def delete_group_announcement(group_id, ann_id):
    in_group('group_announcements', ann_id, group_id)
    supabase_delete('group_announcements', ann_id)
    flash('Announcement removed.', 'success')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))



# ==================== JOIN REQUESTS ====================
@admin_bp.route('/family-groups/<int:group_id>/join-request/<int:req_id>/contacted', methods=['POST'])
@role_required('admin')
def mark_join_contacted(group_id, req_id):
    supabase_update('group_join_requests', req_id, {'is_contacted': True})
    flash('Marked as contacted.', 'success')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))

@admin_bp.route('/family-groups/<int:group_id>/join-request/<int:req_id>/approve', methods=['POST'])
@group_leader_required
def approve_join_request(group_id, req_id):
    # Get the join request
    join_req = in_group('group_join_requests', req_id, group_id)
    
    if join_req:
        # Check if member already exists by email
        existing = supabase_get('members', {'email': f'eq.{join_req.get("email")}'})
        
        if existing:
            member_id = existing[0]['id']
            # Update existing member - add to group and activate
            supabase_update('members', member_id, {
                'status': 'active',
                'is_active': True,
                'approved_at': 'now()',
                'group_id': group_id
            })
        else:
            # Create new member from join request
            result = supabase_insert('members', {
                'full_name': join_req.get('name'),
                'email': join_req.get('email'),
                'phone': join_req.get('phone', ''),
                'password': '',  # They'll need to set password via reset
                'group_id': group_id,
                'status': 'active',
                'is_active': True,
                'approved_at': 'now()'
            })
            member_id = result[0]['id']
        
        # Mark request as contacted/approved
        supabase_update('group_join_requests', req_id, {'is_contacted': True})

        emailed = False
        try:
            from brevo_client import send_group_approval_email
            group = supabase_get_one('family_groups', group_id)
            emailed = send_group_approval_email(join_req.get('email'), join_req.get('name'), group['name'] if group else 'your family group')
        except Exception as e:
            print(f'Approval email failed: {e}')
        if emailed:
            flash(f'{join_req.get("name")} has been approved and added to the group. Confirmation email sent.', 'success')
        else:
            flash(f'{join_req.get("name")} was approved, but the email did not send. Please contact them directly.', 'warning')
    
    return redirect(url_for('admin.manage_single_group', group_id=group_id))

@admin_bp.route('/family-groups/<int:group_id>/join-request/<int:req_id>/reject', methods=['POST'])
@group_leader_required
def reject_join_request(group_id, req_id):
    join_req = in_group('group_join_requests', req_id, group_id)
    supabase_delete('group_join_requests', req_id)
    # Remove the never-approved account so the person can apply again
    email = (join_req or {}).get('email')
    if email and not supabase_get('group_join_requests', {'email': f'eq.{email}', 'is_contacted': 'eq.false'}):
        for member in supabase_get('members', {'email': f'eq.{email}', 'status': 'eq.pending', 'is_active': 'eq.false'}):
            supabase_delete('members', member['id'])
    flash('Join request rejected.', 'info')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))

@admin_bp.route('/family-groups/<int:group_id>/member/<int:member_id>/remove', methods=['POST'])
@group_leader_required
def remove_group_member(group_id, member_id):
    in_group('members', member_id, group_id)
    supabase_update('members', member_id, {'group_id': None})
    flash('Member removed from group.', 'success')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))

# ==================== GROUP GALLERY ====================
@admin_bp.route('/family-groups/<int:group_id>/gallery', methods=['POST'])
@group_leader_required
def upload_group_gallery(group_id):
    photo = request.files.get('photo')
    caption = request.form.get('caption', '')
    if photo and photo.filename:
        try:
            result = upload_image(photo, folder=f'generation/groups/{group_id}/gallery')
            supabase_insert('group_gallery', {
                'group_id': group_id,
                'image_url': result['url'],
                'caption': caption
            })
            flash('Photo uploaded!', 'success')
        except Exception:
            flash('Upload failed.', 'error')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))

@admin_bp.route('/family-groups/<int:group_id>/gallery/<int:photo_id>/delete', methods=['POST'])
@group_leader_required
def delete_group_gallery(group_id, photo_id):
    in_group('group_gallery', photo_id, group_id)
    supabase_delete('group_gallery', photo_id)
    flash('Photo removed.', 'success')
    return redirect(url_for('admin.manage_single_group', group_id=group_id))

# ==================== EDIT (simple content types) ====================
# Field format: (column, label, input type)
EDITABLE = {
    'family-groups': ('family_groups', 'manage_family_groups', ('admin',), 'Family Group', [
        ('name', 'Name', 'text'), ('city', 'City', 'text'), ('leader', 'Leader', 'text'),
        ('meeting_time', 'Meeting time', 'text'), ('meeting_location', 'Meeting location', 'text'),
        ('location_map_url', 'Map link', 'text'), ('description', 'Description', 'textarea'),
        ('what_to_expect', 'What to expect', 'textarea'), ('leader_bio', 'Leader bio', 'textarea'),
        ('leader_phone', 'Leader phone', 'text'), ('contact_email', 'Contact email', 'email')]),
    'retreats': ('retreats', 'manage_retreats', ('admin',), 'Retreat', [
        ('title', 'Title', 'text'), ('description', 'Description', 'textarea'), ('location', 'Location', 'text'),
        ('start_date', 'Start date', 'date'), ('end_date', 'End date', 'date'),
        ('is_upcoming', 'Upcoming', 'checkbox'), ('image_url', 'Image link', 'text')]),
    'prayer-rhythms': ('prayer_rhythms', 'manage_prayer_rhythms', ('admin',), 'Prayer Rhythm', [
        ('title', 'Title', 'text'), ('description', 'Description', 'textarea'), ('schedule', 'Schedule', 'text'),
        ('icon', 'Icon', 'text'), ('display_order', 'Display order', 'number')]),
    'faqs': ('faqs', 'manage_faqs', ('admin',), 'FAQ', [
        ('question', 'Question', 'text'), ('answer', 'Answer', 'textarea'), ('display_order', 'Display order', 'number')]),
    'giving-info': ('giving_info', 'manage_giving', ('admin',), 'Giving Method', [
        ('method', 'Method', 'text'), ('details', 'Details', 'textarea'), ('icon', 'Icon', 'text'),
        ('display_order', 'Display order', 'number')]),
    'story-sections': ('story_sections', 'manage_story', ('admin',), 'Story Section', [
        ('title', 'Title', 'text'), ('content', 'Content', 'textarea'), ('display_order', 'Display order', 'number')]),
    'creatives': ('creatives', 'manage_creatives', ('admin', 'creatives'), 'Creative', [
        ('title', 'Title', 'text'), ('description', 'Description', 'textarea'), ('content_url', 'Content link', 'text')]),
    'media': ('media', 'manage_media', ('admin', 'media'), 'Media', [
        ('title', 'Title', 'text'), ('description', 'Description', 'textarea'), ('media_url', 'Media link', 'text')]),
}

@admin_bp.route('/edit/<kind>/<int:record_id>', methods=['GET', 'POST'])
@login_required
def edit_record(kind, record_id):
    if kind not in EDITABLE:
        abort(404)
    table, list_view, roles, label, fields = EDITABLE[kind]
    user_roles = session.get('admin_user', {}).get('roles', [])
    if 'admin' not in user_roles and not set(roles) & set(user_roles):
        return redirect(url_for('admin.dashboard'))

    record = supabase_get_one(table, record_id)
    if not record:
        abort(404)

    if request.method == 'POST':
        data = {}
        for column, _, kind_of_input in fields:
            value = request.form.get(column, '').strip()
            if kind_of_input == 'checkbox':
                value = value == 'true'
            elif kind_of_input == 'number':
                value = int(value) if value.lstrip('-').isdigit() else 0
            elif kind_of_input == 'date':
                value = value or None
            data[column] = value
        supabase_update(table, record_id, data)
        flash(f'{label} updated.', 'success')
        return redirect(url_for('admin.' + list_view))

    return render_template('admin/edit.html', record=record, fields=fields, label=label,
                           back=url_for('admin.' + list_view))

# ==================== EDIT SCREENS FOR THE LIST PAGES ====================
# kind: table, role, sort order, template, name of the record, name of the list
EDIT_PAGES = {
    'sermons': ('sermons', 'sermons', 'date.desc', 'sermons.html', 'edit_sermon', 'sermons'),
    'blog': ('blog_posts', 'blog', 'created_at.desc', 'blog.html', 'edit_post', 'posts'),
    'events': ('events', 'events', 'event_date.asc', 'events.html', 'edit_event', 'events'),
    'leadership': ('leadership', 'leadership', 'display_order.asc', 'leadership.html', 'edit_leader', 'leaders'),
    'ministries': ('ministries', 'ministries', 'display_order.asc', 'ministries.html', 'edit_ministry', 'ministries'),
}

@admin_bp.route('/<any(sermons, blog, events, leadership, ministries):kind>/<int:record_id>/edit')
@login_required
def edit_listed(kind, record_id):
    table, role, order, template, record_name, list_name = EDIT_PAGES[kind]
    user_roles = session.get('admin_user', {}).get('roles', [])
    if 'admin' not in user_roles and role not in user_roles:
        return redirect(url_for('admin.dashboard'))
    context = {record_name: blank_nulls(supabase_get_one(table, record_id)),
               list_name: supabase_get(table, {'order': order})}
    return render_template('admin/' + template, **context)
