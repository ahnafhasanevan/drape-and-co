from channels.auth import AuthMiddleware
from channels.sessions import CookieMiddleware, SessionMiddleware
from django.urls import path

from apps.accounts.middleware import select_admin_session

from .consumers import ConversationConsumer


authenticated_chat = SessionMiddleware(AuthMiddleware(ConversationConsumer.as_asgi()))


async def admin_chat(scope, receive, send):
    select_admin_session(scope["cookies"])
    return await authenticated_chat(scope, receive, send)


websocket_urlpatterns = [
    path("ws/messages/<uuid:reference>/", CookieMiddleware(authenticated_chat), {"shop_side": False}),
    path("admin/ws/messages/<uuid:reference>/", CookieMiddleware(admin_chat), {"shop_side": True}),
]
