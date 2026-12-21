
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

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