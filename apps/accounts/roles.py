from django.contrib.auth.models import Group, Permission


def setup_seller_group():
    model_names = ("category", "product", "variant")
    codenames = [
        f"{action}_{model_name}"
        for model_name in model_names
        for action in ("view", "add", "change")
    ]
    permissions = list(
        Permission.objects.filter(
            content_type__app_label="catalog", codename__in=codenames
        )
    )
    if len(permissions) != len(codenames):
        raise RuntimeError("Catalog permissions are missing. Run migrate first.")
    group, _ = Group.objects.get_or_create(name="Seller")
    group.permissions.set(permissions)
    return group
