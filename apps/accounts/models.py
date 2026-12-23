from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models.functions import Lower


class ShopUserManager(UserManager):
    @classmethod
    def normalize_email(cls, email):
        return super().normalize_email(email).strip().lower()

    def _create_user_object(self, username, email, password, **extra_fields):
        if not email or not email.strip():
            raise ValueError("A recovery email address is required.")
        return super()._create_user_object(username, email, password, **extra_fields)


class User(AbstractUser):
    email = models.EmailField("email address")
    objects = ShopUserManager()

    @property
    def is_customer(self):
        return self.is_active and not (self.is_staff or self.is_superuser)

    class Meta(AbstractUser.Meta):
        constraints = [
            models.UniqueConstraint(Lower("email"), name="accounts_email_ci_unique"),
            models.CheckConstraint(
                condition=~models.Q(email=""), name="accounts_email_required"
            ),
        ]

    def save(self, *args, **kwargs):
        self.email = type(self).objects.normalize_email(self.email)
        return super().save(*args, **kwargs)
