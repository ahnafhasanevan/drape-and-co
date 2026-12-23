from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.orders.models import SamplePurchase
from apps.orders.samples import FIRST_DAY, LAST_DAY, add_sample_purchases, sample_summary


class Command(BaseCommand):
    help = "Add fictional past purchases for the sales reports and the forecast. Orders and stock are not touched."

    def add_arguments(self, parser):
        parser.add_argument("--start", type=date.fromisoformat, default=FIRST_DAY, metavar="YYYY-MM-DD")
        parser.add_argument("--end", type=date.fromisoformat, default=LAST_DAY, metavar="YYYY-MM-DD")
        parser.add_argument("--clear", action="store_true", help="Remove every sample purchase, and nothing else.")

    def handle(self, *, start, end, clear, **options):
        if clear:
            count = SamplePurchase.objects.count()
            SamplePurchase.objects.all().delete()
            self.stdout.write(self.style.SUCCESS(f"Removed {count} sample purchases. Real orders are unchanged."))
            return
        if start > end:
            raise CommandError("The start date must not be after the end date.")
        added = add_sample_purchases(start, end)
        summary = sample_summary()
        if summary is None:
            raise CommandError("Nothing was added. Run seed_demo first, and choose dates before today.")
        self.stdout.write(self.style.SUCCESS(
            f"Added {added} sample purchases. The shop now has {summary['count']}, "
            f"from {summary['first']} to {summary['last']}. They are fictional."
        ))
