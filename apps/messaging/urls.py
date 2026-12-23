from django.urls import path

from . import views


app_name = "messaging"
urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("start/", views.start, name="start"),
    path("unread/", views.unread, name="unread"),
    path("<uuid:reference>/", views.thread, name="thread"),
    path("<uuid:reference>/updates/", views.updates, name="updates"),
    path("<uuid:reference>/send/", views.send, name="send"),
]
