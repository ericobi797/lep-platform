from .base import APITestBase

URL = "/api/v1/users/"


class UserListTests(APITestBase):
    def usernames(self, response):
        return sorted(u["username"] for u in self.results(response))

    def test_lep_admin_sees_all_users(self):
        self.login_as(self.lep_admin)
        self.assertEqual(
            self.usernames(self.client.get(URL)),
            ["ess_admin", "ess_officer", "lep_admin", "wes_admin", "wes_officer"],
        )

    def test_country_admin_sees_only_own_country_users(self):
        self.login_as(self.wes_admin)
        self.assertEqual(self.usernames(self.client.get(URL)), ["wes_admin", "wes_officer"])

    def test_officer_is_forbidden(self):
        self.login_as(self.wes_officer)
        self.assertError(self.client.get(URL), 403, "permission_denied")

    def test_filter_by_role(self):
        self.login_as(self.lep_admin)
        response = self.client.get(URL, {"role": "country_officer"})
        self.assertEqual(self.usernames(response), ["ess_officer", "wes_officer"])

    def test_response_does_not_expose_sensitive_fields(self):
        self.login_as(self.lep_admin)
        user = self.results(self.client.get(URL))[0]
        self.assertEqual(set(user), {"id", "username", "full_name", "email", "role", "country", "is_active"})
