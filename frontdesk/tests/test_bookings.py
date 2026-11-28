from django.test import TestCase
from django.urls import reverse

from core.models import AuditLog
from core.roles import Role
from core.tests import factories as f
from frontdesk import services
from frontdesk.keywords import match_clinic, normalise
from frontdesk.models import BookingRequest, BookingStatus, Channel


class KeywordMatchTest(TestCase):
    def setUp(self):
        self.paeds = f.clinic("Paediatrics", en=("child", "paediatric"), sw=("watoto", "kliniki ya watoto"))
        self.eye = f.clinic("Eye Clinic", en=("eye", "eyes", "vision"), sw=("macho",))

    def test_kiswahili_request_maps_to_paediatrics(self):
        match = match_clinic("Habari, nataka kuleta mtoto kwa kliniki ya watoto kesho")
        self.assertEqual(match.clinic_name, "Paediatrics")
        self.assertEqual(match.language, "sw")
        self.assertEqual(match.matched_keyword, "kliniki ya watoto")

    def test_english_request_maps_by_whole_word(self):
        self.assertEqual(match_clinic("My eyes are itchy").clinic_name, "Eye Clinic")
        self.assertIsNone(match_clinic("eyebrow threading"))  # no partial-word matches

    def test_no_match_returns_none(self):
        self.assertIsNone(match_clinic("I need to talk to someone"))

    def test_normalise_strips_case_accents_and_punctuation(self):
        self.assertEqual(normalise("  Kliniki   ya WATOTO!! "), "kliniki ya watoto")


class BookingServiceTest(TestCase):
    def setUp(self):
        self.reception = f.user(Role.RECEPTIONIST)
        self.clinic = f.clinic()
        self.slot = f.slot(self.clinic)

    def _request(self, **extra):
        return services.create_request(
            user=self.reception, channel=Channel.PHONE, caller_name="Jane", raw_text="kliniki ya watoto", **extra
        )

    def test_create_sets_clinic_language_and_audit(self):
        request = self._request()
        self.assertEqual(request.matched_clinic, self.clinic)
        self.assertEqual(request.language, "sw")
        self.assertTrue(AuditLog.objects.filter(action="frontdesk.booking_requested").exists())

    def test_confirm_takes_the_slot_and_books_known_patient(self):
        patient = f.patient()
        request = self._request(patient=patient)
        services.confirm(request, self.slot.pk, user=self.reception)
        self.slot.refresh_from_db()
        self.assertEqual(request.status, BookingStatus.CONFIRMED)
        self.assertEqual(self.slot.booked_patient, patient)
        self.assertNotIn(self.slot, services.free_slots(self.clinic))

    def test_slot_cannot_be_confirmed_twice(self):
        services.confirm(self._request(), self.slot.pk, user=self.reception)
        with self.assertRaises(services.SlotTaken):
            services.confirm(self._request(), self.slot.pk, user=self.reception)

    def test_past_slots_are_not_offered(self):
        f.slot(self.clinic, hours_ahead=-2)
        self.assertEqual(services.free_slots(self.clinic), [self.slot])


class BookingViewsTest(TestCase):
    def setUp(self):
        self.clinic = f.clinic()
        self.slot = f.slot(self.clinic)
        self.client.force_login(f.user(Role.RECEPTIONIST))

    def test_full_flow_create_then_one_click_confirm(self):
        response = self.client.post(
            reverse("frontdesk:bookings"),
            {
                "channel": "phone",
                "caller_name": "Jane",
                "caller_phone": "0712 345 678",
                "raw_text": "kliniki ya watoto",
            },
        )
        booking = BookingRequest.objects.get()
        self.assertRedirects(response, reverse("frontdesk:booking_detail", args=[booking.pk]))
        self.assertEqual(booking.caller_phone, "254712345678")

        detail = self.client.get(reverse("frontdesk:booking_detail", args=[booking.pk]))
        self.assertContains(detail, "Confirm this slot")
        self.client.post(reverse("frontdesk:booking_confirm", args=[booking.pk]), {"slot": self.slot.pk})
        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.CONFIRMED)

    def test_form_rejects_bad_phone_and_unknown_patient(self):
        response = self.client.post(
            reverse("frontdesk:bookings"),
            {"channel": "phone", "caller_phone": "12", "patient_id": "GNH-1999-9999", "raw_text": "x"},
        )
        self.assertContains(response, "Enter a Kenyan mobile number")
        self.assertContains(response, "No patient with ID GNH-1999-9999")
        self.assertFalse(BookingRequest.objects.exists())

    def test_list_shows_age_in_hours(self):
        services.create_request(user=None, channel=Channel.WALK_IN, caller_name="Ali", raw_text="child fever")
        self.assertContains(self.client.get(reverse("frontdesk:bookings")), "0h")

    def test_suggest_partial(self):
        response = self.client.get(reverse("frontdesk:booking_suggest"), {"raw_text": "kliniki ya watoto"})
        self.assertContains(response, "Paediatrics")

    def test_clinical_roles_cannot_book(self):
        self.client.force_login(f.user(Role.DOCTOR))
        self.assertEqual(self.client.get(reverse("frontdesk:bookings")).status_code, 403)
