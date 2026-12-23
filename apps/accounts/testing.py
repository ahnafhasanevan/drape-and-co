from django.conf import settings
from django.test import Client


def force_admin_login(browser, user):
    """Equivalent of Client.force_login for the admin tab, without touching the cart."""
    staff = Client()
    staff.force_login(user)
    browser.cookies[settings.ADMIN_SESSION_COOKIE_NAME] = staff.cookies[settings.SESSION_COOKIE_NAME].value
