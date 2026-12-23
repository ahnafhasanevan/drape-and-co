from django.contrib.auth.models import Group, Permission
from django.db.models import Q


def setup_seller_group():
    model_names = ("category", "collection", "product", "storepage", "variant", "variantphoto", "welcomeslide")
    codenames = [
        f"{action}_{model_name}"
        for model_name in model_names
        for action in ("view", "add", "change")
    ]
    order_permissions = (
        "view_order", "change_order", "settle_payment", "view_orderline", "view_deliveryevent",
        "view_paymentattempt", "view_orderemail", "view_samplepurchase", "view_samplepurchaseline",
    )
    permissions = list(Permission.objects.filter(
        Q(content_type__app_label="catalog", codename__in=codenames)
        | Q(content_type__app_label="orders", codename__in=order_permissions)
        | Q(content_type__app_label="messaging", codename="view_conversation")
    ))
    if len(permissions) != len(codenames) + len(order_permissions) + 1:
        raise RuntimeError("Shop permissions are missing. Run migrate first.")
    group, _ = Group.objects.get_or_create(name="Seller")
    group.permissions.set(permissions)
    return group
