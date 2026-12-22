from urllib.parse import parse_qs, urlparse

from rest_framework_simplejwt.exceptions import TokenError

from apps.accounts.models import PendingEmailChange

from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.core import mail
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.test import override_settings

from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

User = get_user_model()

class LoginRateLimitTests(TestCase):

    def setUp(self):
        cache.clear()

        self.client = APIClient()
        self.url = "/api/accounts/login/"

        User.objects.create_user(
            email="login.test@example.com",
            password="StrongPassword123!",
        )

    def test_login_rate_limit_blocks_eleventh_attempt(self):
        responses = []

        for _ in range(11):
            response = self.client.post(
                self.url,
                {
                    "email": "login.test@example.com",
                    "password": "IncorrectPassword123!",
                },
                format="json",
            )

            responses.append(response.status_code)

        self.assertEqual(responses[:10], [400] * 10)
        self.assertEqual(responses[10], 429)

class LoginEmailNormalizationTests(TestCase):

    def setUp(self):
        cache.clear()

        self.client = APIClient()
        self.url = "/api/accounts/login/"

        User.objects.create_user(
            email="login.test@example.com",
            password="StrongPassword123!",
        )

    def test_login_accepts_uppercase_email(self):
        response = self.client.post(
            self.url,
            {
                "email": "LOGIN.TEST@EXAMPLE.COM",
                "password": "StrongPassword123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["user"]["email"],
            "login.test@example.com",
        )
        self.assertIn("access", response.data["tokens"])
        self.assertIn("refresh", response.data["tokens"])

    def test_unverified_user_cannot_login(self):
        user = User.objects.get(
            email="login.test@example.com"
        )
        user.is_active = False
        user.save(update_fields=["is_active"])

        response = self.client.post(
            self.url,
            {
                "email": "login.test@example.com",
                "password": "StrongPassword123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertNotIn("tokens", response.data)

class TokenRefreshTests(TestCase):

    def setUp(self):
        cache.clear()

        self.client = APIClient()
        self.url = "/api/accounts/token/refresh/"

        self.user = User.objects.create_user(
            email="refresh.test@example.com",
            password="StrongPassword123!",
        )

        self.refresh_token = str(
            RefreshToken.for_user(self.user)
        )

    def test_refresh_returns_new_access_and_refresh_tokens(self):
        response = self.client.post(
            self.url,
            {"refresh": self.refresh_token},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertNotEqual(
            response.data["refresh"],
            self.refresh_token,
        )

    def test_old_refresh_token_is_blacklisted_after_rotation(self):
        self.client.post(
            self.url,
            {"refresh": self.refresh_token},
            format="json",
        )

        response = self.client.post(
            self.url,
            {"refresh": self.refresh_token},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    def test_invalid_refresh_token_is_rejected(self):
        response = self.client.post(
            self.url,
            {"refresh": "invalid-token"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

class LogoutTests(TestCase):

    def setUp(self):
        cache.clear()

        self.client = APIClient()
        self.url = "/api/accounts/logout/"

        self.user = User.objects.create_user(
            email="logout.test@example.com",
            password="StrongPassword123!",
        )

        self.other_user = User.objects.create_user(
            email="other.logout@example.com",
            password="StrongPassword123!",
        )

        self.refresh_token = str(
            RefreshToken.for_user(self.user)
        )

        self.other_refresh_token = str(
            RefreshToken.for_user(self.other_user)
        )

        self.client.force_authenticate(user=self.user)

    def test_logout_blacklists_refresh_token(self):
        response = self.client.post(
            self.url,
            {"refresh": self.refresh_token},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["message"],
            "Logout successful.",
        )

        refresh_response = self.client.post(
            "/api/accounts/token/refresh/",
            {"refresh": self.refresh_token},
            format="json",
        )

        self.assertEqual(refresh_response.status_code, 401)

    def test_logout_requires_refresh_token(self):
        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_logout_rejects_invalid_refresh_token(self):
        response = self.client.post(
            self.url,
            {"refresh": "invalid-token"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_user_cannot_logout_another_users_token(self):
        response = self.client.post(
            self.url,
            {"refresh": self.other_refresh_token},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_logout_rejects_non_string_refresh_token(self):
        response = self.client.post(
            self.url,
            {"refresh": ["invalid-token"]},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

class ChangePasswordTests(TestCase):

    def setUp(self):
        cache.clear()

        self.client = APIClient()
        self.url = "/api/accounts/change-password/"

        self.user = User.objects.create_user(
            email="change.password@example.com",
            password="StrongPassword123!",
        )

        self.client.force_authenticate(user=self.user)

    def test_user_can_change_password(self):
        response = self.client.post(
            self.url,
            {
                "current_password": "StrongPassword123!",
                "new_password": "DifferentStrongPass987!",
                "confirm_new_password": "DifferentStrongPass987!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            self.user.check_password("DifferentStrongPass987!")
        )
        self.assertFalse(
            self.user.check_password("StrongPassword123!")
        )

    def test_change_password_rejects_incorrect_current_password(self):
        response = self.client.post(
            self.url,
            {
                "current_password": "WrongPassword123!",
                "new_password": "DifferentStrongPass987!",
                "confirm_new_password": "DifferentStrongPass987!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_change_password_rejects_mismatched_passwords(self):
        response = self.client.post(
            self.url,
            {
                "current_password": "StrongPassword123!",
                "new_password": "DifferentStrongPass987!",
                "confirm_new_password": "AnotherStrongPass987!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_change_password_rejects_weak_password(self):
        response = self.client.post(
            self.url,
            {
                "current_password": "StrongPassword123!",
                "new_password": "123",
                "confirm_new_password": "123",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_change_password_requires_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.post(
            self.url,
            {
                "current_password": "StrongPassword123!",
                "new_password": "DifferentStrongPass987!",
                "confirm_new_password": "DifferentStrongPass987!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    def test_password_change_blacklists_existing_refresh_tokens(self):
        refresh_token = str(RefreshToken.for_user(self.user))

        response = self.client.post(
            self.url,
            {
                "current_password": "StrongPassword123!",
                "new_password": "DifferentStrongPass987!",
                "confirm_new_password": "DifferentStrongPass987!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        refresh_response = self.client.post(
            "/api/accounts/token/refresh/",
            {"refresh": refresh_token},
            format="json",
        )

        self.assertEqual(refresh_response.status_code, 401)


class PasswordResetRequestTests(TestCase):

    def setUp(self):
        cache.clear()
        mail.outbox.clear()

        self.client = APIClient()
        self.url = "/api/accounts/password-reset/"

        self.user = User.objects.create_user(
            email="reset.test@example.com",
            password="StrongPassword123!",
        )

    def test_password_reset_sends_email_for_existing_user(self):
        response = self.client.post(
            self.url,
            {"email": self.user.email},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            [self.user.email],
        )
        self.assertIn("reset-password", mail.outbox[0].body)

    def test_password_reset_does_not_reveal_unknown_email(self):
        response = self.client.post(
            self.url,
            {"email": "unknown@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
        self.assertIn("If an account exists", response.data["message"])


class PasswordResetConfirmTests(TestCase):

    def setUp(self):
        cache.clear()

        self.client = APIClient()
        self.url = "/api/accounts/password-reset/confirm/"

        self.user = User.objects.create_user(
            email="confirm.reset@example.com",
            password="StrongPassword123!",
        )

        self.uid = urlsafe_base64_encode(
            force_bytes(self.user.pk)
        )
        self.token = default_token_generator.make_token(self.user)

        self.valid_payload = {
            "uid": self.uid,
            "token": self.token,
            "new_password": "NewStrongPassword987!",
            "confirm_new_password": "NewStrongPassword987!",
        }

    def test_user_can_reset_password(self):
        response = self.client.post(
            self.url,
            self.valid_payload,
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()
        self.assertTrue(
            self.user.check_password("NewStrongPassword987!")
        )

    def test_reset_token_cannot_be_reused(self):
        self.client.post(
            self.url,
            self.valid_payload,
            format="json",
        )

        response = self.client.post(
            self.url,
            self.valid_payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_password_reset_rejects_invalid_token(self):
        payload = {
            **self.valid_payload,
            "token": "invalid-token",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_password_reset_rejects_mismatched_passwords(self):
        payload = {
            **self.valid_payload,
            "confirm_new_password": "AnotherStrongPassword987!",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_password_reset_rejects_weak_password(self):
        payload = {
            **self.valid_payload,
            "new_password": "123",
            "confirm_new_password": "123",
        }

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_password_reset_blacklists_existing_refresh_tokens(self):
        refresh_token = str(RefreshToken.for_user(self.user))

        response = self.client.post(
            self.url,
            self.valid_payload,
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        refresh_response = self.client.post(
            "/api/accounts/token/refresh/",
            {"refresh": refresh_token},
            format="json",
        )

        self.assertEqual(refresh_response.status_code, 401)

class EmailVerificationTests(TestCase):

    def setUp(self):
        cache.clear()

        self.client = APIClient()
        self.url = "/api/accounts/verify-email/"

        self.user = User.objects.create_user(
            email="verify.test@example.com",
            password="StrongPassword123!",
            is_active=False,
        )

        self.uid = urlsafe_base64_encode(
            force_bytes(self.user.pk)
        )

        self.token = default_token_generator.make_token(
            self.user
        )

    def test_email_verification_activates_user(self):
        response = self.client.post(
            self.url,
            {
                "uid": self.uid,
                "token": self.token,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

        self.assertEqual(
            response.data["message"],
            "Email verified successfully. You can now log in.",
        )

    def test_verification_token_cannot_be_reused(self):
        payload = {
            "uid": self.uid,
            "token": self.token,
        }

        first_response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        second_response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 400)

    def test_invalid_verification_token_is_rejected(self):
        response = self.client.post(
            self.url,
            {
                "uid": self.uid,
                "token": "invalid-token",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_unknown_user_is_rejected(self):
        invalid_uid = urlsafe_base64_encode(
            force_bytes("999999")
        )

        response = self.client.post(
            self.url,
            {
                "uid": invalid_uid,
                "token": self.token,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class ResendVerificationEmailTests(TestCase):

    def setUp(self):
        cache.clear()

        self.client = APIClient()
        self.url = "/api/accounts/resend-verification/"

        self.user = User.objects.create_user(
            email="resend.test@example.com",
            password="StrongPassword123!",
            is_active=False,
        )

    def test_resend_sends_verification_email(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.url,
                {"email": self.user.email},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            [self.user.email],
        )
        self.assertIn(
            "/verify-email?uid=",
            mail.outbox[0].body,
        )

    def test_unknown_email_returns_generic_response(self):
        response = self.client.post(
            self.url,
            {"email": "unknown@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_active_user_does_not_receive_email(self):
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])

        response = self.client.post(
            self.url,
            {"email": self.user.email},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_email_is_normalized(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.url,
                {"email": "  RESEND.TEST@EXAMPLE.COM  "},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            [self.user.email],
        )
class ChangeEmailTests(TestCase):

    def setUp(self):
        cache.clear()

        self.client = APIClient()
        self.user = User.objects.create_user(
            email="change.email@example.com",
            password="StrongPassword123!",
        )

        self.client.force_authenticate(user=self.user)

        self.request_url = "/api/accounts/change-email/"
        self.confirm_url = "/api/accounts/change-email/confirm/"

    def request_email_change(self, new_email):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                self.request_url,
                {
                    "current_password": "StrongPassword123!",
                    "new_email": new_email,
                },
                format="json",
            )

    def get_verification_token(self):
        email_body = mail.outbox[-1].body

        for line in email_body.splitlines():
            if "verify-email-change?token=" in line:
                return parse_qs(urlparse(line).query)["token"][0]

        self.fail(
            f"Verification URL not found in email body:\n{email_body}"
        )

    def test_email_change_request_sends_verification_email(self):
        response = self.request_email_change(
            "new.email@example.com"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            ["new.email@example.com"],
        )
        self.assertEqual(
            self.user.email,
            "change.email@example.com",
        )
        self.assertTrue(
            PendingEmailChange.objects.filter(
                user=self.user,
                new_email="new.email@example.com",
            ).exists()
        )

    def test_successful_email_change(self):
        self.request_email_change("new.email@example.com")
        token = self.get_verification_token()

        response = self.client.post(
            self.confirm_url,
            {"token": token},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()
        self.assertEqual(
            self.user.email,
            "new.email@example.com",
        )
        self.assertFalse(
            PendingEmailChange.objects.filter(
                user=self.user,
            ).exists()
        )

    def test_incorrect_password_rejected(self):
        response = self.client.post(
            self.request_url,
            {
                "current_password": "WrongPassword123!",
                "new_email": "new.email@example.com",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_duplicate_email_rejected(self):
        User.objects.create_user(
            email="existing@example.com",
            password="StrongPassword123!",
        )

        response = self.request_email_change(
            "existing@example.com"
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_verification_token_cannot_be_reused(self):
        self.request_email_change("new.email@example.com")
        token = self.get_verification_token()

        first_response = self.client.post(
            self.confirm_url,
            {"token": token},
            format="json",
        )

        second_response = self.client.post(
            self.confirm_url,
            {"token": token},
            format="json",
        )

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 400)

    def test_invalid_token_rejected(self):
        response = self.client.post(
            self.confirm_url,
            {"token": "invalid-token"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_refresh_tokens_are_invalidated(self):
        refresh = RefreshToken.for_user(self.user)

        self.request_email_change("new.email@example.com")
        token = self.get_verification_token()

        response = self.client.post(
            self.confirm_url,
            {"token": token},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        with self.assertRaises(TokenError):
            RefreshToken(str(refresh))