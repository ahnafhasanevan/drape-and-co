from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from random import Random

from django.db.models import Count, F, Sum
from django.db.models.functions import TruncDate, TruncWeek
from django.utils import timezone

from apps.cart.services import DELIVERY_FEE
from apps.catalog.models import Collection, Product, Variant
from apps.catalog.services import collection_members
from apps.orders.models import DeliveryEvent, DeliveryState, Order, PaymentState, SamplePurchase, SamplePurchaseLine
from apps.orders.services import payment_review_orders

from .forecasting import FORECAST_DAYS, HISTORY_WEEKS, estimate_demand, restock_quantity


ZERO = Decimal("0.00")
SALES_PERIODS = (("day", "Daily"), ("week", "Weekly"), ("month", "Monthly"))
SALES_SOURCES = (("combined", "Orders and sample purchases"), ("recorded", "Recorded orders"), ("demo", "Sales"))
PRIMARY_SEGMENTS = (
    ("print-batik", "Print & Batik", "#287366"),
    ("solid", "Solid", "#aa6546"),
    ("stripe-check", "Stripe & Check", "#477294"),
    ("jacquard", "Dobby & Jacquard", "#8a6632"),
    ("hand-painted", "Hand Painted", "#826184"),
    ("block-print", "Block Print", "#a3515d"),
    ("deep-colours", "Deep colours", "#263d5b"),
)
SEGMENT_BY_CATEGORY = {
    "checks": "stripe-check", "stripes": "stripe-check", "plains": "solid", "dobby": "jacquard",
    "hand-printed": "hand-painted",
}


@dataclass
class SalesTotals:
    orders: int = 0
    units: int = 0
    merchandise: Decimal = ZERO
    delivery: Decimal = ZERO
    gross: Decimal = ZERO

    def add(self, other):
        self.orders += other.orders
        self.units += other.units
        self.merchandise += other.merchandise
        self.delivery += other.delivery
        self.gross += other.gross

    @property
    def average_order(self):
        return self.gross / self.orders if self.orders else ZERO


@dataclass
class History:
    daily: dict = field(default_factory=lambda: defaultdict(SalesTotals))
    weekly_units: dict = field(default_factory=lambda: defaultdict(dict))


@dataclass
class StockSegment:
    key: str
    name: str
    colour: str
    on_hand: int = 0
    reserved: int = 0
    skus: int = 0

    @property
    def available(self):
        return self.on_hand - self.reserved


def week_start(day):
    return day - timedelta(days=day.weekday())


def month_start(day, offset=0):
    year, month = divmod(day.year * 12 + day.month - 1 + offset, 12)
    return date(year, month + 1, 1)


def date_range(start, end):
    return (start + timedelta(days=index) for index in range((end - start).days))


def day_boundary(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def history_start(today):
    return min(month_start(today, -5), week_start(today) - timedelta(weeks=HISTORY_WEEKS))


def confirmed_sales():
    return DeliveryEvent.objects.filter(
        state=DeliveryState.CONFIRMED, order__payment_state=PaymentState.PAID, order__currency="BDT",
    )


def recorded_history(today, include_forecast=False):
    history = History()
    events = confirmed_sales().filter(
        created_at__gte=day_boundary(history_start(today)),
        created_at__lt=day_boundary(today + timedelta(days=1)),
    ).order_by()
    orders = events.values(
        "pk", "order__subtotal", "order__delivery_fee", "order__total", day=TruncDate("created_at"),
    ).annotate(units=Sum("order__lines__quantity", default=0))
    for order in orders.iterator():
        history.daily[order["day"]].add(SalesTotals(
            1, order["units"], order["order__subtotal"], order["order__delivery_fee"], order["order__total"],
        ))

    if include_forecast:
        end = week_start(today)
        lines = events.filter(
            created_at__gte=day_boundary(end - timedelta(weeks=HISTORY_WEEKS)),
            created_at__lt=day_boundary(end),
            order__lines__variant_id__isnull=False,
        ).values("order__lines__variant_id", week=TruncWeek("created_at")).annotate(units=Sum("order__lines__quantity"))
        for line in lines.iterator():
            history.weekly_units[line["order__lines__variant_id"]][line["week"].date()] = line["units"]
    return history


def combined_history(today, include_forecast=False):
    """Recorded orders plus the sample purchases stored by seed_sales."""
    history = recorded_history(today, include_forecast)
    window = (day_boundary(history_start(today)), day_boundary(today + timedelta(days=1)))
    purchases = SamplePurchase.objects.filter(bought_at__gte=window[0], bought_at__lt=window[1]).order_by()
    for row in purchases.values(day=TruncDate("bought_at")).annotate(count=Count("pk"), delivery=Sum("delivery_fee")):
        history.daily[row["day"]].add(SalesTotals(orders=row["count"], delivery=row["delivery"], gross=row["delivery"]))
    lines = SamplePurchaseLine.objects.filter(
        purchase__bought_at__gte=window[0], purchase__bought_at__lt=window[1],
    ).order_by()
    for row in lines.values(day=TruncDate("purchase__bought_at")).annotate(
        units=Sum("quantity"), merchandise=Sum(F("price") * F("quantity")),
    ):
        history.daily[row["day"]].add(SalesTotals(
            units=row["units"], merchandise=row["merchandise"], gross=row["merchandise"],
        ))

    if include_forecast:
        end = week_start(today)
        weekly = lines.filter(
            purchase__bought_at__gte=day_boundary(end - timedelta(weeks=HISTORY_WEEKS)),
            purchase__bought_at__lt=day_boundary(end), variant__isnull=False,
        ).values("variant_id", week=TruncWeek("purchase__bought_at")).annotate(units=Sum("quantity"))
        for row in weekly:
            units = history.weekly_units[row["variant_id"]]
            week = row["week"].date()
            units[week] = units.get(week, 0) + row["units"]
    return history


def demo_history(today, variants):
    """Reproducible examples in memory. No customer, payment or order records are created."""
    history = History()
    for variant in variants:
        probability = Random(f"drape-demo-v1:{variant.sku}").uniform(.08, .30)
        for day in date_range(history_start(today), today + timedelta(days=1)):
            draw = Random(f"drape-demo-v1:{variant.sku}:{day.isoformat()}")
            multiplier = 1.25 if day.weekday() in (4, 5) else .93
            if draw.random() >= probability * multiplier:
                continue
            units = draw.choice((1, 1, 1, 2, 2, 3))
            merchandise = variant.price * units
            history.daily[day].add(SalesTotals(1, units, merchandise, DELIVERY_FEE, merchandise + DELIVERY_FEE))
            weekly = history.weekly_units[variant.pk]
            week = week_start(day)
            weekly[week] = weekly.get(week, 0) + units
    return history


def sum_sales(daily, start, end):
    total = SalesTotals()
    for day in date_range(start, end):
        if day in daily:
            total.add(daily[day])
    return total


def sales_report(daily, today, period):
    tomorrow = today + timedelta(days=1)
    current_week = week_start(today)
    current_month = month_start(today)
    periods = (
        ("Today", today), ("This week", current_week), ("This month", current_month),
    )
    summaries = [(label, start, sum_sales(daily, start, tomorrow)) for label, start in periods]

    if period == "day":
        buckets = [(day, day + timedelta(days=1), day.strftime("%d %b"))
                   for day in date_range(today - timedelta(days=13), tomorrow)]
    elif period == "week":
        starts = [current_week - timedelta(weeks=offset) for offset in reversed(range(12))]
        buckets = [(start, min(start + timedelta(weeks=1), tomorrow), start.strftime("%d %b")) for start in starts]
    else:
        starts = [month_start(today, -offset) for offset in reversed(range(6))]
        buckets = [(start, min(month_start(start, 1), tomorrow), start.strftime("%b %Y")) for start in starts]

    rows = [
        {"start": start, "end": end - timedelta(days=1), "label": label,
         "partial": end == tomorrow, "totals": sum_sales(daily, start, end)}
        for start, end, label in buckets
    ]
    return {
        "summaries": summaries, "buckets": rows, "month": summaries[-1][2],
        "chart": [
            {"label": row["label"], "partial": row["partial"], "gross": row["totals"].gross,
             "orders": row["totals"].orders, "units": row["totals"].units}
            for row in rows
        ],
    }


def inventory_snapshot(variants):
    named = {key: StockSegment(key, label, colour) for key, label, colour in PRIMARY_SEGMENTS}
    deep = Collection.objects.filter(slug="deep-colours", active=True).first()
    deep_ids = set(collection_members(deep).values_list("pk", flat=True)) if deep else set()
    by_variant = {}
    for variant in variants:
        category = variant.product.category
        key = SEGMENT_BY_CATEGORY.get(category.slug, category.slug)
        if key == "stripe-check" and variant.product_id in deep_ids:
            key = "deep-colours"
        if key not in named:
            named[key] = StockSegment(key, category.name, "#707e70")
        segment = named[key]
        segment.skus += 1
        segment.on_hand += variant.on_hand
        segment.reserved += variant.reserved
        by_variant[variant.pk] = segment

    segments = [segment for segment in named.values() if segment.skus]
    available = sum(segment.available for segment in segments)
    full_stock = max((segment.on_hand for segment in segments), default=0)
    rows = []
    sweep = []
    occupied_angle = 0
    for segment in segments:
        if available and segment.available:
            next_angle = occupied_angle + segment.available * 100 / available
            sweep.append(f"{segment.colour} {occupied_angle:.4f}% {next_angle:.4f}%")
            occupied_angle = next_angle
        rows.append({
            "segment": segment,
            "available_width": f"{segment.available / full_stock:.1%}" if full_stock else "0%",
            "reserved_width": f"{segment.reserved / full_stock:.1%}" if full_stock else "0%",
        })

    return {
        "products": Product.objects.filter(active=True).count(),
        "skus": len(variants),
        "on_hand": sum(segment.on_hand for segment in segments),
        "reserved": sum(segment.reserved for segment in segments),
        "available": available,
        "out_of_stock": sum(variant.available == 0 for variant in variants),
        "segments": rows,
        "by_variant": by_variant,
        "stock_mix": f"conic-gradient({', '.join(sweep)})" if len(sweep) > 1 else (sweep[0].split()[0] if sweep else "#e4ded1"),
    }


def inventory_plan(variants, by_variant, weekly_units, today, lead_days, buffer_days):
    end = week_start(today)
    weeks = [end - timedelta(weeks=offset) for offset in reversed(range(1, HISTORY_WEEKS + 1))]
    grouped = {
        segment.key: {
            "segment": segment.name, "total_skus": segment.skus, "eligible": 0,
            "forecast": Fraction(0), "merchandise": Fraction(0), "reorder": 0,
        }
        for segment in by_variant.values()
    }
    rows = []
    for variant in variants:
        history = weekly_units.get(variant.pk, {})
        estimate = estimate_demand([history.get(week, 0) for week in weeks])
        if estimate is None:
            continue
        segment = by_variant[variant.pk]
        target, reorder = restock_quantity(estimate.weekly_units, variant.available, lead_days, buffer_days)
        forecast = estimate.weekly_units * FORECAST_DAYS / 7
        group = grouped[segment.key]
        group["eligible"] += 1
        group["forecast"] += forecast
        group["merchandise"] += forecast * Fraction(variant.price)
        group["reorder"] += reorder
        if reorder:
            rows.append({
                "variant": variant, "segment": segment.name, "forecast": round(float(forecast), 1),
                "target": target, "reorder": reorder, "method": estimate.method,
                "backtest_error": round(float(estimate.backtest_mae), 1),
            })
    rows.sort(key=lambda row: (-row["reorder"], row["variant"].sku))
    eligible = sum(row["eligible"] for row in grouped.values())

    def money(amount):
        return (Decimal(amount.numerator) / amount.denominator).quantize(Decimal("0.01"))

    return {
        "segments": [
            {**row, "forecast": round(float(row["forecast"]), 1), "merchandise": money(row["merchandise"])}
            for row in grouped.values()
        ],
        "rows": rows, "eligible": eligible, "all_skus": len(variants), "days": FORECAST_DAYS,
        "reorder_units": sum(row["reorder"] for row in rows),
        "forecast_units": round(float(sum(row["forecast"] for row in grouped.values())), 1) if eligible else None,
        "projected_merchandise": money(sum(row["merchandise"] for row in grouped.values())),
        "lead_days": lead_days, "buffer_days": buffer_days,
    }


def payment_overview():
    counts = dict(Order.objects.order_by().values("payment_state").annotate(total=Count("pk")).values_list(
        "payment_state", "total",
    ))
    flagged = payment_review_orders(Order.objects.all()).count()
    return {
        "confirmed": counts.get(PaymentState.PAID, 0),
        "pending": counts.get(PaymentState.PENDING, 0),
        "failed": counts.get(PaymentState.FAILED, 0),
        "expired": counts.get(PaymentState.EXPIRED, 0),
        "review": flagged,
        "refunded": counts.get(PaymentState.REFUNDED, 0),
    }


def reporting_variants():
    return list(Variant.objects.filter(product__active=True).select_related("product__category"))
