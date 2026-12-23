import re
import secrets
from io import StringIO
from urllib.parse import urlsplit

from django.contrib.auth.hashers import identify_hasher
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import User
from .testing import force_admin_login


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                        "LOCATION": "account-tests"}},
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class AccountsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = secrets.token_urlsafe(24)
        cls.customer = User.objects.create_user("shila", "Shila@example.test", cls.password)

    def setUp(self):
        cache.clear()

    def test_registration_stores_salted_argon2_and_does_not_grant_staff(self):
        response = self.client.post(reverse("accounts:register"), {
            "username": "anika", "email": "ANIKA@Example.test",
            "password1": self.password, "password2": self.password, "is_staff": "1",
        })
        self.assertRedirects(response, reverse("accounts:profile"))
        registered = User.objects.get(username="anika")
        self.assertEqual(registered.email, "anika@example.test")
        self.assertFalse(registered.is_staff)
        self.assertFalse(registered.groups.exists())
        for user in (registered, self.customer):
            self.assertEqual(identify_hasher(user.password).decode(user.password)["variety"], "argon2id")
            self.assertTrue(user.check_password(self.password))
            self.assertFalse(user.check_password("wrong-password"))
        self.assertNotEqual(registered.password, self.customer.password)

    def test_email_uniqueness_and_password_validation(self):
        response = self.client.post(reverse("accounts:register"), {
            "username": "new-customer", "email": "SHILA@EXAMPLE.TEST",
            "password1": "12345678", "password2": "12345678",
        })
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertIn("email", form.errors)
        self.assertIn("password2", form.errors)
        self.assertFalse(User.objects.filter(username="new-customer").exists())

    def test_profile_login_logout_and_password_change(self):
        profile = reverse("accounts:profile")
        self.assertRedirects(self.client.get(profile), reverse("accounts:login") + "?next=" + profile)
        response = self.client.post(reverse("accounts:login"), {
            "username": self.customer.username, "password": self.password,
            "next": "https://example.test/elsewhere",
        })
        self.assertRedirects(response, profile)
        self.client.post(profile, {"first_name": "Shila", "is_superuser": True})
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.first_name, "Shila")
        self.assertFalse(self.customer.is_superuser)
        new_password = secrets.token_urlsafe(24)
        response = self.client.post(reverse("accounts:change"), {
            "old_password": self.password, "new_password1": new_password,
            "new_password2": new_password,
        })
        self.assertRedirects(response, reverse("accounts:change_done"))
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.check_password(new_password))
        self.assertFalse(self.customer.check_password(self.password))
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.assertEqual(self.client.post(reverse("accounts:logout")).status_code, 302)
        self.assertEqual(self.client.get(profile).status_code, 302)

    def test_reset_is_generic_and_token_is_single_use(self):
        reset = reverse("accounts:reset")
        unknown = self.client.post(reset, {"email": "nobody@example.test"})
        self.assertEqual(len(mail.outbox), 0)
        known = self.client.post(reset, {"email": "SHILA@example.test"}, secure=True)
        self.assertEqual(known.url, unknown.url)
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r"https://[^\s]+", mail.outbox[0].body).group(0)
        response = self.client.get(urlsplit(link).path, secure=True, follow=True)
        self.assertTrue(response.context["validlink"])
        new_password = secrets.token_urlsafe(24)
        response = self.client.post(
            response.request["PATH_INFO"],
            {"new_password1": new_password, "new_password2": new_password},
            secure=True,
        )
        self.assertRedirects(response, reverse("accounts:reset_done"))
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.check_password(self.password))
        self.assertTrue(self.customer.check_password(new_password))
        revisit = self.client.get(urlsplit(link).path, follow=True)
        self.assertFalse(revisit.context["validlink"])

    def test_storefront_and_admin_share_bounded_login_attempts(self):
        for _ in range(5):
            self.client.post(reverse("accounts:login"), {
                "username": self.customer.username, "password": "incorrect",
            })
        response = self.client.post(reverse("accounts:login"), {
            "username": self.customer.username, "password": self.password,
        }, REMOTE_ADDR="192.0.2.2")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.customer.is_staff = True
        self.customer.save(update_fields=["is_staff"])
        denied = self.client.post(reverse("admin:login"), {
            "username": self.customer.username, "password": self.password,
        })
        self.assertEqual(denied.status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_seller_can_manage_catalog_but_cannot_manage_accounts(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 302)
        for _ in range(2):
            call_command("setup_shop_roles", seller=self.customer.username, stdout=StringIO())
        self.customer.refresh_from_db()
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 302)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 302)
        force_admin_login(self.client, self.customer)
        self.assertEqual(self.client.get(reverse("admin:catalog_product_changelist")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:accounts_user_changelist")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:auth_group_changelist")).status_code, 403)
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_superuser)
        self.assertEqual(self.customer.groups.count(), 1)

    def test_profile_write_requires_csrf(self):
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.customer)
        response = browser.post(reverse("accounts:profile"), {"first_name": "Changed"})
        self.assertEqual(response.status_code, 403)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.first_name, "")
