from django.conf import settings
from django.contrib.auth import logout
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.exceptions import PermissionDenied


def select_admin_session(cookies):
    # The browser also sends the shop's root cookie under /admin/. Never fall
    # back to it, even on the first visit to admin login or a chat reconnect.
    cookies.pop(settings.SESSION_COOKIE_NAME, None)
    if settings.ADMIN_SESSION_COOKIE_NAME in cookies:
        cookies[settings.SESSION_COOKIE_NAME] = cookies[settings.ADMIN_SESSION_COOKIE_NAME]


class ShopSessionMiddleware(SessionMiddleware):
    """Give requests under /admin/ a separate, path-scoped Django session."""

    def process_request(self, request):
        request.is_admin_path = request.path_info.startswith(settings.ADMIN_COOKIE_PATH)
        if request.is_admin_path:
            select_admin_session(request.COOKIES)
        super().process_request(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        # A pre-upgrade login or a customer promoted to staff must not keep
        # shopping on the authority of their old storefront session.
        if not request.is_admin_path and request.user.is_authenticated and not request.user.is_customer:
            logout(request)
            if request.method not in ("GET", "HEAD", "OPTIONS", "TRACE"):
                raise PermissionDenied("Sign in with a customer account to shop.")

    def process_response(self, request, response):
        response = super().process_response(request, response)
        if request.is_admin_path and settings.SESSION_COOKIE_NAME in response.cookies:
            # Keep Django's normal expiry, security flags and logout deletion.
            cookie = response.cookies.pop(settings.SESSION_COOKIE_NAME)
            cookie.set(settings.ADMIN_SESSION_COOKIE_NAME, cookie.value, cookie.coded_value)
            cookie["path"] = settings.ADMIN_COOKIE_PATH
            response.cookies[cookie.key] = cookie
        return response
