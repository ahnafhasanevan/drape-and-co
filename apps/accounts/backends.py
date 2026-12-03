from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.core.cache import cache
from django.utils.crypto import salted_hmac


def _key(scope, value):
    digest = salted_hmac("shop.login." + scope, value).hexdigest()
    return f"login:{scope}:{digest}"


def _record_failure(key, duration):
    if cache.add(key, 1, timeout=duration):
        return
    try:
        cache.incr(key)
    except ValueError:
        # An attempt can arrive just as the existing cooldown expires.
        cache.add(key, 1, timeout=duration)


class ThrottledModelBackend(ModelBackend):
    """Bound failed sign-ins through both the storefront and Django admin."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        if request is None:
            return super().authenticate(request, username, password, **kwargs)
        source = request.META.get("REMOTE_ADDR", "unknown")
        if getattr(settings, "TRUST_CLIENT_IP_HEADER", False):
            source = request.META.get("HTTP_X_DRAPE_CLIENT_IP") or source
        account_key = _key("account", username.casefold())
        source_key = _key("source", source)
        attempts = cache.get_many([account_key, source_key])
        if attempts.get(account_key, 0) >= 5 or attempts.get(source_key, 0) >= 50:
            return None
        user = super().authenticate(request, username, password, **kwargs)
        if user is not None:
            cache.delete(account_key)
            return user
        for key in (account_key, source_key):
            _record_failure(key, duration=300)
        return None

    async def aauthenticate(self, request, username=None, password=None, **kwargs):
        return await sync_to_async(self.authenticate)(request, username, password, **kwargs)
