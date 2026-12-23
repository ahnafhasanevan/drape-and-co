import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.payments.release import release_unpaid_orders


class Command(BaseCommand):
    help = "Put stock back on sale from orders that were not paid in time."

    def add_arguments(self, parser):
        parser.add_argument("--every", type=int, metavar="SECONDS", help="Keep running and check at this interval.")

    def handle(self, *, every=None, **options):
        last_held = 0
        while True:
            released, held = release_unpaid_orders()
            if not every or released or held != last_held:
                self.stdout.write(f"Released {released} unpaid order(s). {held} still held.")
            if not every:
                return
            last_held = held
            close_old_connections()
            time.sleep(every)
