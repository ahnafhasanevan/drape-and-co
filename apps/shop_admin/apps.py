from django.contrib.admin.apps import AdminConfig


class ShopAdminConfig(AdminConfig):
    default_site = "apps.shop_admin.site.ShopAdminSite"
