from django.core.management.base import BaseCommand

from apps.payments.release import release_unpaid_orders


class Command(BaseCommand):
    help = "Put stock back on sale from orders that were not paid in time. The worker does this every minute."

    def handle(self, **options):
        released, held = release_unpaid_orders()
        self.stdout.write(f"Released {released} unpaid order(s). {held} still held.")
