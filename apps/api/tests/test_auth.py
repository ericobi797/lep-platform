from datetime import timedelta

from rest_framework.authtoken.models import Token

from .base import PASSWORD, APITestBase, make_user

TOKEN_URL = "/api/v1/auth/token/"


class TokenAuthTests(APITestBase):
    def obtain(self, username, password=PASSWORD):
        return self.client.post(TOKEN_URL, {"username": username, "password": password}, format="json")

    def test_login_returns_token_and_expiry(self):
        response = self.obtain("wes_officer")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("token", body)
        self.assertIn("expires_at", body)
        self.assertEqual(body["user"]["role"], "country_officer")
        self.assertEqual(body["user"]["country"], "WES")

    def test_token_authenticates_requests(self):
        token = self.obtain("wes_officer").json()["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.get("/api/v1/me/").json()["username"], "wes_officer")

    def test_new_login_revokes_previous_token(self):
        first = self.obtain("wes_officer").json()["token"]
        self.obtain("wes_officer")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {first}")
        self.assertEqual(self.client.get("/api/v1/me/").status_code, 401)

    def test_wrong_password_is_rejected_without_detail(self):
        response = self.obtain("wes_officer", "wrong-password")
        error = self.assertError(response, 400, "validation_error")
        self.assertNotIn("token", response.json())
        # Same message whether the user exists or not.
        unknown = self.obtain("no_such_user", "wrong-password").json()["error"]
        self.assertEqual(error["details"], unknown["details"])

    def test_requests_without_credentials_get_401(self):
        self.assertError(self.client.get("/api/v1/records/"), 401, "not_authenticated")

    def test_invalid_token_gets_401(self):
        self.client.credentials(HTTP_AUTHORIZATION="Token not-a-real-token")
        self.assertError(self.client.get("/api/v1/records/"), 401, "authentication_failed")

    def test_expired_token_is_rejected_and_deleted(self):
        token = Token.objects.create(user=self.wes_officer)
        Token.objects.filter(pk=token.pk).update(created=token.created - timedelta(hours=9))
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        self.assertError(self.client.get("/api/v1/me/"), 401)
        self.assertFalse(Token.objects.filter(pk=token.pk).exists())

    def test_logout_revokes_token(self):
        token = self.obtain("wes_officer").json()["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.post("/api/v1/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/v1/me/").status_code, 401)

    def test_inactive_user_cannot_log_in(self):
        self.wes_officer.is_active = False
        self.wes_officer.save()
        self.assertError(self.obtain("wes_officer"), 400)

    def test_user_without_role_is_forbidden(self):
        self.login_as(make_user("no_role"))
        error = self.assertError(self.client.get("/api/v1/countries/"), 403, "permission_denied")
        self.assertIn("no role", error["message"])


class RateLimitTests(APITestBase):
    def test_login_attempts_are_rate_limited(self):
        for _ in range(5):
            self.client.post(TOKEN_URL, {"username": "wes_officer", "password": "bad"}, format="json")
        response = self.client.post(TOKEN_URL, {"username": "wes_officer", "password": PASSWORD}, format="json")
        error = self.assertError(response, 429, "throttled")
        self.assertGreater(error["retry_after_seconds"], 0)

    def test_record_writes_are_rate_limited(self):
        from unittest import mock

        from apps.api.throttling import WriteRateThrottle

        self.login_as(self.wes_officer)
        payload = {"program": "cash", "district": self.wes_district.pk, "registration_date": "2026-01-01"}
        with mock.patch.object(WriteRateThrottle, "rate", "2/min", create=True):
            for n in range(2):
                response = self.client.post(
                    "/api/v1/records/", {**payload, "beneficiary_reference": f"WES-1000{n}"}, format="json"
                )
                self.assertEqual(response.status_code, 201, response.content)
            response = self.client.post(
                "/api/v1/records/", {**payload, "beneficiary_reference": "WES-10009"}, format="json"
            )
            self.assertError(response, 429, "throttled")
            # Reads are not counted against the write limit.
            self.assertEqual(self.client.get("/api/v1/records/").status_code, 200)
