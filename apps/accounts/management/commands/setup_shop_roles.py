from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.roles import setup_seller_group


class Command(BaseCommand):
    help = "Set up the Seller group and optionally assign an existing user to it."

    def add_arguments(self, parser):
        parser.add_argument("--seller", metavar="USERNAME")

    @transaction.atomic
    def handle(self, *args, **options):
        group = setup_seller_group()
        if username := options["seller"]:
            users = get_user_model().objects
            try:
                user = users.select_for_update().get(username=username)
            except users.model.DoesNotExist:
                raise CommandError(f"No account with username {username!r}.") from None
            user.groups.add(group)
            user.is_staff = True
            user.save(update_fields=["is_staff"])
        self.stdout.write(self.style.SUCCESS("Seller permissions configured."))
