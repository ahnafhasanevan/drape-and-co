from django.urls import path

from .consumers import ConversationConsumer


websocket_urlpatterns = [path("ws/messages/<uuid:reference>/", ConversationConsumer.as_asgi())]
