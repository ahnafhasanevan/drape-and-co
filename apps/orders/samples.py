"""Fictional past purchases that give the sales reports and the forecast something to read.

They live in their own tables. They are not orders, so they have no customer, payment, delivery
or stock effect, and nothing that works with orders ever sees them.
"""
from datetime import date, datetime, time, timedelta
from random import Random

from django.db import transaction
from django.db.models import Max, Min
from django.utils import timezone

from apps.cart.services import DELIVERY_FEE
from apps.catalog.models import Variant

from .models import SamplePurchase, SamplePurchaseLine


FIRST_DAY, LAST_DAY = date(2026, 7, 1), date(2026, 12, 31)
PURCHASES_PER_DAY = 23
WEEKEND = {4: 1.35, 5: 1.3}  # Friday and Saturday


def sample_summary():
    """The number of sample purchases and the days they cover. None when there are none."""
    count = SamplePurchase.objects.count()
    if not count:
        return None
    days = SamplePurchase.objects.aggregate(first=Min("bought_at"), last=Max("bought_at"))
    return {"count": count, **{name: timezone.localtime(moment).date() for name, moment in days.items()}}


def _demand(variant):
    """How popular a variant is, and how that changes. The same SKU always gets the same answer."""
    draw = Random(f"drape-samples-v1:{variant.sku}")
    return draw.lognormvariate(0, .85), draw.uniform(-.45, .75)


def _purchases_on(day, progress, variants, demand):
    draw = Random(f"drape-samples-v1:{day.isoformat()}")
    weights = [popularity * (1 + trend * progress) for popularity, trend in demand]
    busy = WEEKEND.get(day.weekday(), .88) * (.9 + .25 * progress) * draw.uniform(.8, 1.2)
    for number in range(1, round(PURCHASES_PER_DAY * busy) + 1):
        chosen = {}
        for _ in range(draw.choices((1, 2, 3), (62, 28, 10))[0]):
            variant = draw.choices(variants, weights)[0]
            chosen[variant.pk] = (variant, draw.choices((1, 2, 3), (80, 16, 4))[0])
        moment = datetime.combine(day, time(9)) + timedelta(seconds=draw.randrange(13 * 3600))
        yield SamplePurchase(
            number=f"S{day:%Y%m%d}-{number:03d}", bought_at=timezone.make_aware(moment), delivery_fee=DELIVERY_FEE,
        ), chosen.values()


@transaction.atomic
def add_sample_purchases(first=FIRST_DAY, last=LAST_DAY):
    """Fill the days that have none yet, up to yesterday. Returns how many purchases were added."""
    last = min(last, timezone.localdate() - timedelta(days=1))
    variants = list(Variant.objects.filter(product__active=True).order_by("sku"))
    if not variants:
        return 0
    demand = [_demand(variant) for variant in variants]
    filled = set(SamplePurchase.objects.values_list("bought_at__date", flat=True).distinct())
    purchases, lines = [], []
    season = max(1, (LAST_DAY - FIRST_DAY).days)
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        if day in filled:
            continue
        progress = min(1, max(0, (day - FIRST_DAY).days / season))
        for purchase, chosen in _purchases_on(day, progress, variants, demand):
            purchases.append(purchase)
            lines += [
                SamplePurchaseLine(purchase=purchase, variant=variant, price=variant.price, quantity=quantity)
                for variant, quantity in chosen
            ]
    SamplePurchase.objects.bulk_create(purchases, batch_size=1000)
    SamplePurchaseLine.objects.bulk_create(lines, batch_size=1000)
    return len(purchases)
