from datetime import timedelta

from django.utils import timezone

from apps.records.models import BeneficiaryRecord

from .base import APITestBase

URL = "/api/v1/records/"


class RecordListTests(APITestBase):
    def references(self, response):
        return sorted(r["beneficiary_reference"] for r in self.results(response))

    def test_country_user_sees_only_own_country(self):
        self.login_as(self.wes_officer)
        self.assertEqual(self.references(self.client.get(URL)), ["WES-00001", "WES-00002", "WES-00003"])

    def test_lep_admin_sees_all_and_can_filter_by_country(self):
        self.login_as(self.lep_admin)
        self.assertEqual(self.client.get(URL).json()["count"], 5)
        self.assertEqual(self.references(self.client.get(URL, {"country": "ess"})), ["ESS-00001", "ESS-00002"])

    def test_country_filter_cannot_widen_access(self):
        self.login_as(self.wes_officer)
        self.assertEqual(self.client.get(URL, {"country": "ESS"}).json()["count"], 0)

    def test_filter_by_status_and_date(self):
        self.login_as(self.wes_admin)
        self.assertEqual(self.references(self.client.get(URL, {"status": "enrolled"})), ["WES-00003"])
        since = (timezone.localdate() - timedelta(days=10)).isoformat()
        self.assertEqual(self.references(self.client.get(URL, {"registered_from": since})), ["WES-00001", "WES-00002"])

    def test_invalid_filter_value_is_400(self):
        self.login_as(self.wes_admin)
        self.assertError(self.client.get(URL, {"status": "archived"}), 400, "validation_error")

    def test_pagination(self):
        self.login_as(self.lep_admin)
        body = self.client.get(URL, {"page_size": 2}).json()
        self.assertEqual(body["count"], 5)
        self.assertEqual(len(body["results"]), 2)
        self.assertIsNotNone(body["next"])

    def test_record_shape_hides_internal_ids(self):
        self.login_as(self.wes_officer)
        record = self.results(self.client.get(URL))[0]
        self.assertEqual(
            set(record),
            {"id", "beneficiary_reference", "country", "district", "program", "status",
             "registration_date", "created_by", "created_at", "updated_at"},
        )
        self.assertEqual(len(record["id"]), 36)  # UUID, not the database id

    def test_other_country_record_detail_is_not_found(self):
        self.login_as(self.wes_officer)
        self.assertError(self.client.get(f"{URL}{self.ess_records[0].public_id}/"), 404)

    def test_own_record_detail(self):
        self.login_as(self.wes_officer)
        response = self.client.get(f"{URL}{self.wes_records[0].public_id}/")
        self.assertEqual(response.json()["beneficiary_reference"], "WES-00001")


class RecordCreateTests(APITestBase):
    def payload(self, **overrides):
        data = {
            "beneficiary_reference": "WES-00100",
            "district": self.wes_district.pk,
            "program": "cash",
            "registration_date": timezone.localdate().isoformat(),
        }
        data.update(overrides)
        return data

    def test_officer_creates_record_in_own_country(self):
        self.login_as(self.wes_officer)
        response = self.client.post(URL, self.payload(), format="json")
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual(body["country"], "WES")
        self.assertEqual(body["status"], "pending")  # the country's initial status
        self.assertEqual(body["created_by"], "wes_officer")

    def test_country_in_payload_is_ignored(self):
        self.login_as(self.wes_officer)
        response = self.client.post(URL, self.payload(country="ESS", status="enrolled"), format="json")
        self.assertEqual(response.status_code, 201)
        record = BeneficiaryRecord.objects.get(public_id=response.json()["id"])
        self.assertEqual(record.country, self.wes)
        self.assertEqual(record.status, "pending")

    def test_district_from_another_country_is_rejected(self):
        self.login_as(self.wes_officer)
        error = self.assertError(
            self.client.post(URL, self.payload(district=self.ess_district.pk), format="json"), 400
        )
        self.assertIn("district", error["details"])

    def test_duplicate_reference_is_rejected(self):
        self.login_as(self.wes_officer)
        error = self.assertError(
            self.client.post(URL, self.payload(beneficiary_reference="WES-00001"), format="json"), 400
        )
        self.assertIn("non_field_errors", error["details"])

    def test_same_reference_allowed_in_another_country(self):
        self.login_as(self.ess_officer)
        response = self.client.post(
            URL, self.payload(beneficiary_reference="WES-00001", district=self.ess_district.pk), format="json"
        )
        self.assertEqual(response.status_code, 201, response.content)

    def test_future_registration_date_is_rejected(self):
        self.login_as(self.wes_officer)
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        error = self.assertError(self.client.post(URL, self.payload(registration_date=tomorrow), format="json"), 400)
        self.assertIn("registration_date", error["details"])

    def test_missing_required_fields(self):
        self.login_as(self.wes_officer)
        error = self.assertError(self.client.post(URL, {}, format="json"), 400)
        self.assertTrue({"beneficiary_reference", "program", "registration_date"} <= set(error["details"]))

    def test_district_required_by_country_configuration(self):
        self.login_as(self.wes_officer)
        error = self.assertError(self.client.post(URL, self.payload(district=None), format="json"), 400)
        self.assertIn("district", error["details"])

    def test_lep_admin_cannot_create_records(self):
        self.login_as(self.lep_admin)
        self.assertError(self.client.post(URL, self.payload(), format="json"), 403)


class RecordTransitionTests(APITestBase):
    def url(self, record):
        return f"{URL}{record.public_id}/transition/"

    def test_country_admin_moves_record_along_workflow(self):
        self.login_as(self.wes_admin)
        response = self.client.post(self.url(self.wes_records[0]), {"status": "verified"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["status"], "verified")

    def test_transition_not_in_workflow_is_rejected(self):
        self.login_as(self.wes_admin)
        error = self.assertError(
            self.client.post(self.url(self.wes_records[0]), {"status": "exited"}, format="json"), 400
        )
        self.assertIn("status", error["details"])

    def test_officer_cannot_change_status(self):
        self.login_as(self.wes_officer)
        self.assertError(self.client.post(self.url(self.wes_records[0]), {"status": "verified"}, format="json"), 403)

    def test_admin_of_other_country_gets_not_found(self):
        self.login_as(self.ess_admin)
        self.assertError(self.client.post(self.url(self.wes_records[0]), {"status": "verified"}, format="json"), 404)
