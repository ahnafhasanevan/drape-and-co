from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("", views.welcome, name="landing"),
    path("welcome/", views.welcome, name="welcome"),
    path("home/", views.home, name="home"),
    path("shop/", views.shop, name="shop"),
    path("shop/<slug:slug>/", views.detail, name="detail"),
    path("collections/", views.collections, name="collections"),
    path("collections/<slug:collection_slug>/", views.shop, name="collection"),
    path("finder/", views.finder, name="finder"),
    path("saved/", views.saved_products, name="saved_products"),
    path("saved/<slug:slug>/", views.change_saved_product, name="change_saved_product"),
    path("info/<slug:slug>/", views.store_page, name="store_page"),
    path("site-map/", views.sitemap, name="sitemap"),
]
