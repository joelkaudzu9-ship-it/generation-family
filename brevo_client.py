import os
import requests
from markupsafe import escape
from dotenv import load_dotenv
from siteurl import SITE_URL

load_dotenv()

BREVO_API_KEY = os.getenv('BREVO_API_KEY')
BREVO_FROM_EMAIL = os.getenv('BREVO_FROM_EMAIL', 'gizmokzu@gmail.com')
BREVO_TO_EMAIL = os.getenv('BREVO_TO_EMAIL', 'gizmokzu@gmail.com')
BREVO_FROM_NAME = os.getenv('BREVO_FROM_NAME', 'The Generation Family')
BREVO_LIST_ID = int(os.getenv('BREVO_LIST_ID', '3'))


# ==================== TRANSACTIONAL EMAILS ====================

def send_contact_notification(name, email, subject, message):
    """Send email to church when someone submits the contact form."""
    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    safe_name, safe_email, safe_subject, safe_message = (escape(v or '') for v in (name, email, subject, message))
    data = {
        "sender": {
            "name": BREVO_FROM_NAME,
            "email": BREVO_FROM_EMAIL
        },
        "to": [{
            "email": BREVO_TO_EMAIL,
            "name": "TGF Admin"
        }],
        "subject": f"New Contact Message: {subject or 'No Subject'}",
        "htmlContent": f"""
        <div style="font-family: Arial, sans-serif; max-width:600px; margin:0 auto;">
            <h2 style="color:#D4AF37;">New Message from Website</h2>
            <p><strong>Name:</strong> {safe_name}</p>
            <p><strong>Email:</strong> {safe_email}</p>
            <p><strong>Subject:</strong> {safe_subject or 'N/A'}</p>
            <hr style="border:1px solid #eee;">
            <p style="white-space: pre-line;">{safe_message}</p>
            <hr style="border:1px solid #eee;">
            <p style="color:#999; font-size:12px;">Sent from the Generation Family website contact form.</p>
        </div>
        """
    }
    
    response = requests.post(url, headers=headers, json=data, timeout=15)
    print(f"DEBUG send_contact_notification: status={response.status_code}")
    if response.status_code not in [200, 201]:
        print(f"Brevo contact notification failed: {response.status_code} - {response.text}")
    return response.status_code in [200, 201]


def send_subscriber_welcome(email):
    """Send welcome email to new subscriber."""
    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    data = {
        "sender": {
            "name": BREVO_FROM_NAME,
            "email": BREVO_FROM_EMAIL
        },
        "to": [{
            "email": email
        }],
        "subject": "Welcome to The Generation Family",
        "htmlContent": f"""
        <div style="font-family: Arial, sans-serif; max-width:600px; margin:0 auto; background:#0a0a0a; color:#fff; padding:40px 30px; border-radius:12px;">
            <h1 style="color:#D4AF37; text-align:center;">Welcome to The Generation Family</h1>
            <p style="text-align:center; font-size:16px; color:#ccc;">Thank you for subscribing. You'll receive updates, sermon notifications, and event reminders straight to your inbox.</p>
            <div style="text-align:center; margin:30px 0;">
                <a href="{SITE_URL}/" style="background:#D4AF37; color:#000; padding:12px 30px; text-decoration:none; border-radius:50px; font-weight:bold;">Visit Our Website</a>
            </div>
            <p style="color:#666; font-size:12px; text-align:center;">If you did not subscribe, you can ignore this email.</p>
        </div>
        """
    }
    
    response = requests.post(url, headers=headers, json=data, timeout=15)
    print(f"DEBUG send_subscriber_welcome: status={response.status_code}")
    return response.status_code in [200, 201]


# ==================== NEWSLETTER SUBSCRIPTION ====================

def add_subscriber_to_brevo(email, name=None):
    url = "https://api.brevo.com/v3/contacts"
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    
    data = {
        "email": email,
        "listIds": [BREVO_LIST_ID],
        "updateEnabled": True
    }
    
    if name:
        parts = name.split(' ', 1)
        data["attributes"] = {
            "FIRSTNAME": parts[0],
            "LASTNAME": parts[1] if len(parts) > 1 else ""
        }
    
    response = requests.post(url, headers=headers, json=data, timeout=15)
    print(f"DEBUG add_subscriber_to_brevo: status={response.status_code}")
    
    if response.status_code not in [200, 201, 204]:
        print(f"Brevo add contact failed: {response.status_code} - {response.text}")
        return False
    
    return True

def remove_subscriber(email):
    """Take someone off the newsletter list."""
    response = requests.post(
        f"https://api.brevo.com/v3/contacts/lists/{BREVO_LIST_ID}/contacts/remove",
        headers={"accept": "application/json", "api-key": BREVO_API_KEY, "content-type": "application/json"},
        json={"emails": [email]}, timeout=15)
    # Brevo answers 400 when the address is already off the list
    return response.status_code in [200, 201, 204] or 'already removed' in response.text.lower()


def send_newsletter_to_all(subject, content, unsubscribe_link):
    """Send a newsletter to all contacts in the Brevo list."""
    
    # Step 1: Get all contacts from the list
    list_url = f"https://api.brevo.com/v3/contacts/lists/{BREVO_LIST_ID}/contacts"
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY
    }
    
    contacts, offset = [], 0
    while True:
        response = requests.get(list_url, headers=headers, params={'limit': 500, 'offset': offset}, timeout=15)
        if response.status_code != 200:
            print(f"Failed to fetch contacts: {response.status_code} - {response.text}")
            return False
        page = response.json().get('contacts', [])
        contacts += page
        offset += 500
        if len(page) < 500:
            break
    contacts = [c for c in contacts if not c.get('emailBlacklisted')]
    
    if not contacts:
        print("No contacts in the list.")
        return False
    
    # Step 2: Send to each contact
    send_url = "https://api.brevo.com/v3/smtp/email"
    send_headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    
    success_count = 0
    
    for contact in contacts:
        contact_email = contact.get('email')
        if not contact_email:
            continue
        
        data = {
            "sender": {
                "name": BREVO_FROM_NAME,
                "email": BREVO_FROM_EMAIL
            },
            "to": [{
                "email": contact_email
            }],
            "subject": subject,
            "htmlContent": f"""
            <div style="font-family: Arial, sans-serif; max-width:600px; margin:0 auto; background:#0a0a0a; color:#fff; padding:30px; border-radius:12px;">
                <div style="text-align:center; margin-bottom:20px;">
                    <h2 style="color:#D4AF37;">The Generation Family</h2>
                </div>
                <div style="background:#111; padding:25px; border-radius:8px; color:#ccc; line-height:1.8;">
                    {content}
                </div>
                <div style="margin-top:25px; padding-top:20px; border-top:1px solid #1a1a1a; text-align:center;">
                    <p style="color:#666; font-size:12px;">
                        You received this email because you subscribed via our website.<br>
                        <a href="{unsubscribe_link(contact_email)}" style="color:#D4AF37;">Unsubscribe</a>
                    </p>
                </div>
            </div>
            """
        }
        
        send_response = requests.post(send_url, headers=send_headers, json=data, timeout=15)
        
        if send_response.status_code in [200, 201]:
            success_count += 1
        else:
            print(f"Failed to send to {contact_email}: {send_response.status_code}")
    
    print(f"Newsletter sent to {success_count}/{len(contacts)} contacts.")
    return success_count > 0

def send_group_approval_email(email, name, group_name):
    name, group_name = str(escape(name or '')), str(escape(group_name or ''))
    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    data = {
        "sender": {"name": BREVO_FROM_NAME, "email": BREVO_FROM_EMAIL},
        "to": [{"email": email, "name": name}],
        "subject": f"Welcome to {group_name}!",
        "htmlContent": f"""
        <div style="font-family: Arial, sans-serif; max-width:600px; margin:0 auto; background:#0a0a0a; color:#fff; padding:40px 30px; border-radius:12px;">
            <h1 style="color:#D4AF37; text-align:center;">Welcome to {group_name}!</h1>
            <p style="text-align:center; font-size:16px; color:#ccc;">Hi {name},</p>
            <p style="text-align:center; font-size:16px; color:#ccc;">Your request to join <strong style="color:#D4AF37;">{group_name}</strong> has been approved. You are now part of the family!</p>
            <p style="text-align:center; font-size:14px; color:#ccc;">Log in with this email to see your group. If you have not set a password yet, use <a href="{SITE_URL}/member/forgot-password" style="color:#D4AF37;">Forgot your password</a>.</p>
            <div style="text-align:center; margin:30px 0;">
                <a href="{SITE_URL}/family-groups" style="background:#D4AF37; color:#000; padding:12px 30px; text-decoration:none; border-radius:50px; font-weight:bold;">View Your Groups</a>
            </div>
            <p style="color:#666; font-size:12px; text-align:center;">The Generation Family — Revival in me. Awakening through us.</p>
        </div>
        """
    }
    response = requests.post(url, headers=headers, json=data, timeout=15)
    return response.status_code in [200, 201]

def send_password_reset(email, name, link):
    """Email a one-hour password reset link to a member."""
    response = requests.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={"accept": "application/json", "api-key": BREVO_API_KEY, "content-type": "application/json"},
        json={
            "sender": {"name": BREVO_FROM_NAME, "email": BREVO_FROM_EMAIL},
            "to": [{"email": email}],
            "subject": "Reset your password",
            "htmlContent": f"""<div style="font-family:Arial,sans-serif;max-width:560px;margin:0 auto">
                <p>Hi {escape(name or 'there')},</p>
                <p>Use this link to choose a new password. It works once, for one hour.</p>
                <p><a href="{link}">Choose a new password</a></p>
                <p>If you did not ask for this, you can ignore this email.</p></div>"""
        },
        timeout=15)
    if response.status_code not in [200, 201]:
        print(f"Brevo password reset failed: {response.status_code} - {response.text}")
    return response.status_code in [200, 201]


def check_email_setup(to_email):
    """Send a test email and report, in plain words, what Brevo said. Returns (ok, lines)."""
    if not BREVO_API_KEY:
        return False, ['BREVO_API_KEY is not set on the server (Render > Environment).']
    headers = {"accept": "application/json", "api-key": BREVO_API_KEY, "content-type": "application/json"}
    lines, ok = [f'Sending as: {BREVO_FROM_EMAIL}'], True
    try:
        senders = requests.get("https://api.brevo.com/v3/senders", headers=headers, timeout=15)
        if senders.status_code != 200:
            return False, lines + [f'Brevo refused the connection ({senders.status_code}): {senders.text[:300]}']
        verified = [s.get('email', '').lower() for s in senders.json().get('senders', []) if s.get('active')]
        if BREVO_FROM_EMAIL.lower() in verified:
            lines.append('That sender address is verified in Brevo.')
        else:
            ok = False
            lines.append('That sender address is NOT verified in Brevo, so emails from it are rejected. '
                         f'Verified senders: {", ".join(verified) or "none"}.')
        found = requests.get("https://api.brevo.com/v3/contacts/lists", headers=headers,
                             params={'limit': 50}, timeout=15)
        if found.status_code == 200:
            lists = {item['id']: item.get('name', '') for item in found.json().get('lists', [])}
            if BREVO_LIST_ID in lists:
                lines.append(f'Newsletter list: {BREVO_LIST_ID} ({lists[BREVO_LIST_ID]}).')
            else:
                ok = False
                choices = ', '.join(f'{number} ({name})' for number, name in lists.items()) or 'none, so create one in Brevo'
                lines.append(f'Newsletter list {BREVO_LIST_ID} does not exist. Set BREVO_LIST_ID in Render to one of: {choices}.')
        sent = requests.post(
            "https://api.brevo.com/v3/smtp/email", headers=headers, timeout=15,
            json={"sender": {"name": BREVO_FROM_NAME, "email": BREVO_FROM_EMAIL},
                  "to": [{"email": to_email}],
                  "subject": "Website email test",
                  "htmlContent": "<p>The website can send email.</p>"})
        if sent.status_code in [200, 201]:
            lines.append(f'Brevo accepted a test email to {to_email}. Check the inbox and spam folder. '
                         'If it does not arrive, look in Brevo under Transactional > Logs for the reason.')
        else:
            ok = False
            lines.append(f'Brevo did not send it ({sent.status_code}): {sent.text[:300]}')
    except requests.RequestException as error:
        return False, lines + [f'Could not reach Brevo: {type(error).__name__}']
    return ok, lines


def send_new_sermon_notification(sermon_title, speaker, audio_url, description=''):
    """Send email to all subscribers when a new sermon is uploaded."""
    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    
    data = {
        "sender": {
            "name": BREVO_FROM_NAME,
            "email": BREVO_FROM_EMAIL
        },
        "to": [{
            "email": BREVO_TO_EMAIL
        }],
        "subject": f"New Sermon: {sermon_title}",
        "htmlContent": f"""
        <div style="font-family: Arial, sans-serif; max-width:600px; margin:0 auto; background:#0a0a0a; color:#fff; padding:30px; border-radius:12px;">
            <div style="text-align:center; margin-bottom:20px;">
                <h2 style="color:#D4AF37;">The Generation Family</h2>
                <p style="color:#ccc; font-size:14px;">New Sermon Available</p>
            </div>
            <div style="background:#111; padding:25px; border-radius:8px; text-align:center;">
                <h3 style="color:#D4AF37; margin-bottom:10px;">{sermon_title}</h3>
                <p style="color:#999; margin-bottom:5px;">Speaker: {speaker}</p>
                <p style="color:#ccc; font-size:14px; line-height:1.6; margin:15px 0;">{description}</p>
                <div style="margin-top:20px;">
                    <a href="{audio_url}" style="background:#D4AF37; color:#000; padding:12px 30px; text-decoration:none; border-radius:50px; font-weight:bold; display:inline-block;">Listen Now</a>
                </div>
            </div>
            <p style="color:#666; font-size:12px; text-align:center; margin-top:20px;">
                You received this because you subscribed via our website.<br>
                <a href="https://app.brevo.com/unsubscribe" style="color:#D4AF37;">Unsubscribe</a>
            </p>
        </div>
        """
    }
    
    response = requests.post(url, headers=headers, json=data, timeout=15)
    return response.status_code in [200, 201]

def send_retreat_registration_confirmation(name, email, retreat):
    """Send a receipt to a person after their retreat registration is saved."""
    if not BREVO_API_KEY:
        return False
    safe_name = str(escape(name or 'there'))
    safe_title = str(escape(retreat.get('title') or 'Retreat'))
    safe_location = str(escape(retreat.get('location') or 'To be confirmed'))
    start = str(escape(retreat.get('start_date') or ''))
    end = str(escape(retreat.get('end_date') or ''))
    date_text = start + (f' – {end}' if end else '')
    response = requests.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={"accept": "application/json", "api-key": BREVO_API_KEY, "content-type": "application/json"},
        json={
            "sender": {"name": BREVO_FROM_NAME, "email": BREVO_FROM_EMAIL},
            "to": [{"email": email, "name": name}],
            "subject": f"Registration received: {retreat.get('title') or 'TGF Retreat'}",
            "htmlContent": f"""<div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;padding:32px;color:#211d14">
                <p style="letter-spacing:.14em;text-transform:uppercase;color:#92721c;font-size:12px;font-weight:bold">The Generation Family</p>
                <h1 style="font-family:Georgia,serif;font-weight:normal">Your registration is received.</h1>
                <p>Hello {safe_name},</p>
                <p>Thank you for registering for <strong>{safe_title}</strong>. We have received your details and the team will follow up with any further arrangements.</p>
                <p><strong>Dates:</strong> {date_text}<br><strong>Location:</strong> {safe_location}</p>
                <p style="color:#6b6559;font-size:13px">Keep this email as your registration receipt. If you need to update your details, contact The Generation Family.</p>
                <p>The Generation Family</p>
            </div>"""
        },
        timeout=15
    )
    if response.status_code not in [200, 201]:
        print(f"Brevo retreat confirmation failed: {response.status_code} - {response.text}")
    return response.status_code in [200, 201]
