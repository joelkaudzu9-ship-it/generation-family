"""One place that says what the website's address is.

Set SITE_URL on Render (for example https://www.yourchurch.org) once the real domain is connected.
Until then the address Render gives the site is used.
"""
import os


def configured_site_url():
    """The address from settings, or None when none is set."""
    value = os.getenv('SITE_URL') or os.getenv('RENDER_EXTERNAL_URL')
    return value.strip().rstrip('/') if value and value.strip() else None


# For emails and feeds, which have no visitor to read the address from
SITE_URL = configured_site_url() or 'https://generation-family.onrender.com'
