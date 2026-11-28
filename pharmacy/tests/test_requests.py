import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from core.models import AuditLog, User
from core.roles import Role
from pharmacy import services
from pharmacy.checks import fix_list
from pharmacy.models import MedicineRequest, RequestStatus


class FixListTest(SimpleTestCase):
    def test_incomplete_request_gives_plain_language_fixes(self):
        req = MedicineRequest(medicine="Dolutegravir", strength="", form="tablet", reason="  ")
        self.assertEqual(
            fix_list(req),
            [
                "Add the strength (for example 500 mg)",
                "Add the reason the hospital needs this medicine",
                "Attach the supporting document (motivation letter or evidence)",
            ],
        )

    def test_complete_request_has_no_fixes(self):
        req = MedicineRequest(medicine="Ceftriaxone", strength="1 g", form="injection", reason="Shortage")
        req.attachment.name = "medicine_requests/letter.pdf"
        self.assertEqual(fix_list(req), [])


MEDIA = tempfile.mkdtemp(prefix="kamilisha-test-media-")


@override_settings(MEDIA_ROOT=MEDIA)
class MedicineRequestFlowTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", "--no-files", stdout=io.StringIO())
        cls.doctor = User.objects.get(username="doctor")
        cls.pharmacist = User.objects.get(username="pharmacist")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def submitted(self) -> MedicineRequest:
        return MedicineRequest.objects.filter(status=RequestStatus.SUBMITTED).first()

    def test_seeded_incomplete_requests_store_their_fix_list(self):
        req = MedicineRequest.objects.get(medicine="Dolutegravir/Lamivudine/Tenofovir")
        self.assertIn("Add the strength (for example 500 mg)", req.missing_fields)

    def test_live_check_returns_fix_list(self):
        self.client.force_login(self.doctor)
        body = self.client.post(reverse("pharmacy:check"), {"medicine": "Empagliflozin"}, HTTP_HX_REQUEST="true")
        self.assertContains(body, "Add the strength")
        self.assertContains(body, "Attach the supporting document")

    def test_incomplete_submit_stays_draft_with_missing_fields(self):
        self.client.force_login(self.doctor)
        self.client.post(reverse("pharmacy:medicine_requests"), {"medicine": "Metformin XR", "action": "submit"})
        req = MedicineRequest.objects.get(medicine="Metformin XR")
        self.assertEqual(req.status, RequestStatus.DRAFT)
        self.assertEqual(len(req.missing_fields), 4)
        self.assertTrue(AuditLog.objects.filter(action="pharmacy.draft_saved", object_id=str(req.pk)).exists())

    def test_complete_submit_goes_to_pharmacy(self):
        self.client.force_login(self.doctor)
        data = {
            "medicine": "Metformin XR",
            "strength": "500 mg",
            "form": "tablet",
            "reason": "Better tolerated",
            "attachment": SimpleUploadedFile("letter.txt", b"synthetic"),
            "action": "submit",
        }
        self.client.post(reverse("pharmacy:medicine_requests"), data)
        req = MedicineRequest.objects.get(medicine="Metformin XR")
        self.assertEqual(req.status, RequestStatus.SUBMITTED)
        self.assertEqual(req.missing_fields, [])
        self.assertTrue(AuditLog.objects.filter(action="pharmacy.request_submitted", object_id=str(req.pk)).exists())

    def test_return_requires_a_reason(self):
        req = self.submitted()
        with self.assertRaises(services.ServiceError):
            services.return_request(self.pharmacist, req, "   ")
        self.client.force_login(self.pharmacist)
        self.client.post(reverse("pharmacy:decide", args=[req.pk]), {"decision": "return", "reason": ""})
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.SUBMITTED)

        self.client.post(reverse("pharmacy:decide", args=[req.pk]), {"decision": "return", "reason": "Add dosing"})
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.RETURNED)
        self.assertEqual(req.return_reason, "Add dosing")
        self.assertTrue(AuditLog.objects.filter(action="pharmacy.request_returned", object_id=str(req.pk)).exists())

    def test_pharmacist_approves(self):
        req = self.submitted()
        self.client.force_login(self.pharmacist)
        self.client.post(reverse("pharmacy:decide", args=[req.pk]), {"decision": "approve"})
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.APPROVED)
        self.assertEqual(req.reviewed_by, self.pharmacist)
        self.assertTrue(AuditLog.objects.filter(action="pharmacy.request_approved", object_id=str(req.pk)).exists())

    def test_non_pharmacist_cannot_approve(self):
        req = self.submitted()
        for role in (Role.DOCTOR, Role.NURSE, Role.SUPERVISOR, Role.RECEPTIONIST):
            user = User.objects.create_user(username=f"x-{role}", password="x", role=role)
            self.client.force_login(user)
            response = self.client.post(reverse("pharmacy:decide", args=[req.pk]), {"decision": "approve"})
            self.assertEqual(response.status_code, 403, role)
            with self.assertRaises(services.ServiceError):
                services.approve(user, req)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.SUBMITTED)

    def test_requester_sees_return_reason_and_can_resubmit(self):
        req = MedicineRequest.objects.get(status=RequestStatus.RETURNED)
        owner = req.requested_by
        self.client.force_login(owner)
        page = self.client.get(reverse("pharmacy:medicine_requests"))
        self.assertContains(page, req.return_reason)
        data = {
            "medicine": req.medicine,
            "strength": req.strength,
            "form": req.form,
            "reason": req.reason + " Cost table attached.",
            "action": "submit",
        }
        self.client.post(reverse("pharmacy:edit", args=[req.pk]), data)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.SUBMITTED)

    def test_other_users_cannot_edit_someone_elses_request(self):
        req = MedicineRequest.objects.filter(status=RequestStatus.DRAFT).exclude(requested_by=self.doctor).first()
        self.client.force_login(self.doctor)
        self.assertEqual(self.client.get(reverse("pharmacy:edit", args=[req.pk])).status_code, 404)
