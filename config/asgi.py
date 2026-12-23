import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django_application = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import OriginValidator

from apps.messaging.routing import websocket_urlpatterns


application = ProtocolTypeRouter({
    "http": django_application,
    "websocket": OriginValidator(
        URLRouter(websocket_urlpatterns),
        ["https://localhost", "https://127.0.0.1", "https://[::1]"],
    ),
})
