import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.orders.emails import send_waiting_emails
from apps.payments.refunds import follow_refunds
from apps.payments.release import release_unpaid_orders


EMAIL_SECONDS = 5
# Each check may ask SSLCOMMERZ about every overdue payment, so it runs less often.
RELEASE_SECONDS = 60


class Command(BaseCommand):
    help = "Send order emails, release stock from unpaid orders and follow refunds until stopped."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Do each job one time, then stop.")

    def handle(self, *, once=False, **options):
        next_release = last_held = 0
        while True:
            if time.monotonic() >= next_release:
                released, held = release_unpaid_orders()
                if released or held != last_held:
                    self.stdout.write(f"Released {released} unpaid order(s). {held} still held.")
                follow_refunds()
                last_held, next_release = held, time.monotonic() + RELEASE_SECONDS
            if sent := send_waiting_emails():
                self.stdout.write(f"Sent {sent} order email(s).")
            if once:
                return
            close_old_connections()
            time.sleep(EMAIL_SECONDS)
