from .base import APITestBase


class CountryEndpointTests(APITestBase):
    def codes(self, response):
        return [c["code"] for c in self.results(response)]

    def test_lep_admin_lists_all_countries(self):
        self.login_as(self.lep_admin)
        self.assertEqual(self.codes(self.client.get("/api/v1/countries/")), ["ESS", "WES"])

    def test_country_user_lists_only_own_country(self):
        self.login_as(self.wes_officer)
        self.assertEqual(self.codes(self.client.get("/api/v1/countries/")), ["WES"])

    def test_country_detail_includes_configuration(self):
        self.login_as(self.wes_admin)
        body = self.client.get(f"/api/v1/countries/{self.wes.pk}/").json()
        self.assertEqual(body["code"], "WES")
        self.assertEqual(body["configuration"]["initial_status"], "pending")
        self.assertIn("transitions", body["configuration"])
        self.assertEqual(body["districts"][0]["name"], "Westeros Central")
        self.assertEqual(body["programs"][0]["code"], "cash")

    def test_other_country_detail_is_not_found(self):
        self.login_as(self.wes_officer)
        self.assertError(self.client.get(f"/api/v1/countries/{self.ess.pk}/"), 404, "not_found")

    def test_country_endpoints_are_read_only(self):
        self.login_as(self.lep_admin)
        self.assertEqual(self.client.post("/api/v1/countries/", {"code": "ULT"}).status_code, 405)


class CountryDashboardTests(APITestBase):
    def test_country_admin_sees_own_country_statistics(self):
        self.login_as(self.wes_admin)
        body = self.client.get(f"/api/v1/countries/{self.wes.pk}/dashboard/").json()
        self.assertEqual(body["country"]["code"], "WES")
        self.assertEqual(body["totals"]["beneficiaries"], 3)
        self.assertEqual(body["totals"]["registered_recently"], 2)  # one record is 90 days old
        self.assertEqual(body["by_status"]["pending"], 2)
        self.assertEqual(body["by_status"]["enrolled"], 1)
        self.assertEqual(body["by_program"], [{"code": "cash", "name": "Cash Transfer", "total": 3}])

    def test_other_country_dashboard_is_not_found(self):
        self.login_as(self.ess_officer)
        self.assertError(self.client.get(f"/api/v1/countries/{self.wes.pk}/dashboard/"), 404)

    def test_lep_admin_can_view_any_country_dashboard(self):
        self.login_as(self.lep_admin)
        body = self.client.get(f"/api/v1/countries/{self.ess.pk}/dashboard/").json()
        self.assertEqual(body["totals"]["beneficiaries"], 2)


class CentralDashboardTests(APITestBase):
    URL = "/api/v1/dashboard/"

    def test_lep_admin_gets_consolidated_statistics(self):
        self.login_as(self.lep_admin)
        response = self.client.get(self.URL)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["totals"], {"countries": 2, "beneficiaries": 5, "registered_recently": 4})
        self.assertEqual(body["by_status"]["pending"], 4)
        per_country = {c["code"]: c["beneficiaries"] for c in body["countries"]}
        self.assertEqual(per_country, {"WES": 3, "ESS": 2})

    def test_figures_come_from_the_database(self):
        self.make_record(self.ess, "ESS-00003", self.ess_records[0].registration_date, "pending")
        self.login_as(self.lep_admin)
        per_country = {c["code"]: c["beneficiaries"] for c in self.client.get(self.URL).json()["countries"]}
        self.assertEqual(per_country["ESS"], 3)

    def test_country_roles_are_forbidden(self):
        for user in (self.wes_admin, self.wes_officer):
            self.login_as(user)
            self.assertError(self.client.get(self.URL), 403, "permission_denied")

    def test_anonymous_is_unauthorized(self):
        self.assertError(self.client.get(self.URL), 401)
