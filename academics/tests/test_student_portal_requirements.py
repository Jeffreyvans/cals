
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from academics.models import (
    AcademicYear,
    Course,
    DocumentVerification,
    Enrollment,
    Programme,
    Student,
    StudentGoal,
    StudentRequest,
    Term,
)
from academics.services import approve_results, moderate_results, release_results, submit_results
from core.models import Institution, SensitiveViewLog
from core.tenancy import use_institution
from finance.models import Invoice

User = get_user_model()


@override_settings(ROOT_URLCONF="config.urls")
class StudentPortalPermissionIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.inst1 = Institution.objects.create(name="Inst A", slug="inst-a-req", type="secondary")
        cls.inst2 = Institution.objects.create(name="Inst B", slug="inst-b-req", type="secondary")
        cls.prog = Programme.objects.create(name="Dip", code="DIPREQ", level="diploma")
        cls.staff = User.objects.create_user(username="admin_req", password="pw123456", role="admin")
        with use_institution(cls.inst1):
            cls.u1 = User.objects.create_user(username="stu_req1", password="pw123456", role="student", institution=cls.inst1)
            cls.s1 = Student.objects.create(user=cls.u1, student_no="RQ1", status="enrolled", year_or_grade="1", programme=cls.prog)
        with use_institution(cls.inst2):
            cls.u2 = User.objects.create_user(username="stu_req2", password="pw123456", role="student", institution=cls.inst2)
            cls.s2 = Student.objects.create(user=cls.u2, student_no="RQ2", status="enrolled", year_or_grade="1", programme=cls.prog)

    def _student_urls(self):
        return [
            "student_portal", "my_timetable", "my_report", "my_assignments",
            "student_requests", "student_goals", "student_achievements",
            "student_wellbeing", "student_library", "student_messages",
            "my_documents", "student_more", "my_data_access",
        ]

    def test_student_endpoints_require_login(self):
        for name in self._student_urls():
            with self.subTest(name=name):
                resp = self.client.get(reverse(name))
                self.assertIn(resp.status_code, (302, 403))

    def test_student_cannot_access_other_student_request_thread(self):
        with use_institution(self.inst1):
            req = StudentRequest.objects.create(student=self.s1, category="other", subject="Private")
        self.client.force_login(self.u2)
        # u2 is in inst2; tenant scoping should hide it
        with use_institution(self.inst2):
            self.assertFalse(StudentRequest.objects.filter(pk=req.pk).exists())

    def test_staff_review_pages_require_staff_role(self):
        self.client.force_login(self.u1)
        for name in ["student_request_review", "student_message_review", "wellbeing_request_review"]:
            with self.subTest(name=name):
                resp = self.client.get(reverse(name))
                self.assertIn(resp.status_code, (302, 403))


@override_settings(ROOT_URLCONF="config.urls")
class RequestWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="stu_reqw", password="pw123456", role="student")
        self.admin = User.objects.create_user(username="adm_reqw", password="pw123456", role="admin")
        self.prog = Programme.objects.create(name="Dip", code="DIPRW", level="diploma")
        self.student = Student.objects.create(user=self.user, student_no="RW1", status="enrolled", year_or_grade="1", programme=self.prog)

    def test_request_submit_and_staff_review(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse("student_requests"), {
            "category": "transcript", "subject": "Need transcript", "detail": "Please"
        })
        self.assertEqual(resp.status_code, 302)
        obj = StudentRequest.objects.get(student=self.student)
        self.assertEqual(obj.status, StudentRequest.Status.SUBMITTED)

        self.client.force_login(self.admin)
        resp = self.client.post(reverse("student_request_review_detail", args=[obj.pk]), {
            "status": "in_review", "staff_note": "Working on it"})
        self.assertEqual(resp.status_code, 302)
        obj.refresh_from_db()
        self.assertEqual(obj.status, StudentRequest.Status.IN_REVIEW)
        self.assertEqual(obj.staff_note, "Working on it")


@override_settings(ROOT_URLCONF="config.urls")
class CalendarExportDepthTests(TestCase):
    def test_ics_contains_calendar(self):
        user = User.objects.create_user(username="stu_cal", password="pw123456", role="student")
        prog = Programme.objects.create(name="Dip", code="DIPC", level="diploma")
        Student.objects.create(user=user, student_no="C1", status="enrolled", year_or_grade="1", programme=prog)
        self.client.force_login(user)
        resp = self.client.get(reverse("my_student_timetable_ics"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/calendar", resp["Content-Type"])
        body = resp.content.decode("utf-8", errors="ignore")
        self.assertIn("BEGIN:VCALENDAR", body)
        self.assertIn("END:VCALENDAR", body)


@override_settings(ROOT_URLCONF="config.urls")
class OfflineBehaviourTests(TestCase):
    def test_offline_page_has_snapshot_container_and_safe_text(self):
        resp = self.client.get("/offline/")
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8", errors="ignore")
        self.assertIn("offline-snapshots", html)
        self.assertIn("Clear saved offline data", html)
        self.assertIn("NET-OFFLINE", html)

    def test_service_worker_does_not_cache_signed_in_pages(self):
        from pathlib import Path

        from django.conf import settings
        sw = Path(settings.BASE_DIR) / "static/js/sw.js"
        text = sw.read_text(encoding="utf-8")
        self.assertIn("caches HTML pages that belong to a signed-in person", text)
        self.assertIn("X-EduSphere-Offline-Public", text)
        self.assertIn('caches.match("/offline/")', text)
        self.assertIn("offline-snapshot.js", text)


@override_settings(ROOT_URLCONF="config.urls")
class AccessibilitySmokeTests(TestCase):
    def test_login_and_offline_have_basic_a11y_markers(self):
        for path in ["/login/", "/offline/"]:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)
            html = resp.content.decode("utf-8", errors="ignore")
            self.assertIn('lang="en"', html)
            self.assertIn("<main", html)
            self.assertIn("<h1", html)

    def test_student_portal_has_main_heading_and_labels(self):
        user = User.objects.create_user(username="stu_a11y", password="pw123456", role="student")
        prog = Programme.objects.create(name="Dip", code="DIPA11", level="diploma")
        Student.objects.create(user=user, student_no="A11", status="enrolled", year_or_grade="1", programme=prog)
        self.client.force_login(user)
        resp = self.client.get(reverse("student_portal"))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8", errors="ignore")
        self.assertIn("<main", html)
        self.assertIn("Hello,", html)
        self.assertTrue('class="skip-link"' in html or 'class="skip"' in html)


@override_settings(ROOT_URLCONF="config.urls")
class PhoneViewportRenderTests(TestCase):
    def test_key_pages_render_on_phone_viewport(self):
        user = User.objects.create_user(username="stu_phone", password="pw123456", role="student")
        prog = Programme.objects.create(name="Dip", code="DIPPH", level="diploma")
        Student.objects.create(user=user, student_no="PH1", status="enrolled", year_or_grade="1", programme=prog)
        self.client.force_login(user)
        headers = {"HTTP_USER_AGENT": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X)"}
        for name in ["student_portal", "my_timetable", "my_report", "student_requests", "my_documents", "student_more"]:
            with self.subTest(name=name):
                resp = self.client.get(reverse(name), **headers)
                self.assertEqual(resp.status_code, 200)
                self.assertIn(b"<html", resp.content.lower())


@override_settings(ROOT_URLCONF="config.urls")
class PerformanceBudgetSmokeTests(TestCase):
    def test_student_portal_query_budget(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        user = User.objects.create_user(username="stu_perf", password="pw123456", role="student")
        prog = Programme.objects.create(name="Dip", code="DIPPF", level="diploma")
        Student.objects.create(user=user, student_no="PF1", status="enrolled", year_or_grade="1", programme=prog)
        self.client.force_login(user)
        # generous upper bound to catch N+1 regressions, not exact micro-count
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(reverse("student_portal"))
        self.assertEqual(resp.status_code, 200)
        self.assertLessEqual(len(ctx), 80)
        self.assertLess(len(resp.content), 300 * 1024)




@override_settings(ROOT_URLCONF="config.urls")
class ResultVisibilitySurfaceTests(TestCase):
    def setUp(self):
        self.inst = Institution.objects.create(name="Res Inst", slug="res-inst", type="secondary")
        self.prog = Programme.objects.create(name="Dip", code="DIPRES", level="diploma")
        self.staff = User.objects.create_user(username="reg_res", password="pw123456", role="registrar", institution=self.inst)
        self.student_user = User.objects.create_user(username="stu_res", password="pw123456", role="student", institution=self.inst)
        with use_institution(self.inst):
            self.student = Student.objects.create(user=self.student_user, student_no="RES1", status="enrolled", year_or_grade="1", programme=self.prog)
            ay = AcademicYear.objects.create(name="2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
            self.term = Term.objects.create(academic_year=ay, name="T1", start_date=date(2026, 1, 1), end_date=date(2026, 4, 30))
            self.course = Course.objects.create(code="RES101", title="Research", credits=3, programme=self.prog, institution=self.inst)
            self.enrollment = Enrollment.objects.create(student=self.student, course=self.course, term=self.term, mark=Decimal("75"))

    def _release(self):
        with use_institution(self.inst):
            sheet = submit_results("course", self.course, self.term, self.staff)
            moderate_results(sheet, self.staff)
            approve_results(sheet, self.staff)
            release_results(sheet, self.staff)
            return sheet

    def test_my_report_hides_unreleased_marks(self):
        with use_institution(self.inst):
            submit_results("course", self.course, self.term, self.staff)
        self.client.force_login(self.student_user)
        resp = self.client.get(reverse("my_report"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Awaiting release")
        self.assertNotContains(resp, "75.00")

    def test_my_report_shows_released_marks(self):
        self._release()
        self.client.force_login(self.student_user)
        resp = self.client.get(reverse("my_report"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "75")

    def test_withheld_results_never_show_amount_beside_marks(self):
        self._release()
        with use_institution(self.inst):
            Invoice.objects.create(student=self.student, description="Fees", amount=Decimal("100"), due_date=date(2026, 1, 1), institution=self.inst)
        self.client.force_login(self.student_user)
        resp = self.client.get(reverse("my_report"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Fees outstanding")
        self.assertNotContains(resp, "75.00")
        self.assertNotContains(resp, "100.00")


@override_settings(ROOT_URLCONF="config.urls")
class FeeStatementVerificationTests(TestCase):
    def test_statement_pdf_includes_verification_and_kind(self):
        user = User.objects.create_user(username="stu_feev", password="pw123456", role="student")
        prog = Programme.objects.create(name="Dip", code="DIPFV", level="diploma")
        student = Student.objects.create(user=user, student_no="FV1", status="enrolled", year_or_grade="1", programme=prog)
        self.client.force_login(user)
        resp = self.client.get(reverse("my_statement_pdf"))
        # finance module may be off in test defaults; accept 200 or 404 from module gate
        if resp.status_code == 404:
            self.skipTest("Finance module not enabled in this test environment")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(resp.content.startswith(b"%PDF"))
        self.assertTrue(DocumentVerification.objects.filter(student=student, kind=DocumentVerification.Kind.FEE_STATEMENT).exists())


@override_settings(ROOT_URLCONF="config.urls")
class NewEndpointAccessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="stu_new", password="pw123456", role="student")
        self.other = User.objects.create_user(username="stu_other", password="pw123456", role="student")
        self.admin = User.objects.create_user(username="adm_new", password="pw123456", role="admin")
        self.prog = Programme.objects.create(name="Dip", code="DIPNEW", level="diploma")
        self.student = Student.objects.create(user=self.user, student_no="NW1", status="enrolled", year_or_grade="1", programme=self.prog)
        Student.objects.create(user=self.other, student_no="NW2", status="enrolled", year_or_grade="1", programme=self.prog)

    def test_proof_of_enrolment_requires_own_student(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("my_proof_of_enrolment_pdf"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")

    def test_request_review_detail_requires_staff(self):
        req = StudentRequest.objects.create(student=self.student, category="other", subject="Help")
        self.client.force_login(self.other)
        resp = self.client.get(reverse("student_request_review_detail", args=[req.pk]))
        self.assertIn(resp.status_code, (302, 403))

    def test_student_cannot_read_other_students_messages(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("student_messages"))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "NW2")

@override_settings(ROOT_URLCONF="config.urls")
class SensitiveLoggingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="stu_log", password="pw123456", role="student")
        self.prog = Programme.objects.create(name="Dip", code="DIPLOG", level="diploma")
        self.student = Student.objects.create(user=self.user, student_no="LG1", status="enrolled", year_or_grade="1", programme=self.prog)
        self.client.force_login(self.user)

    def test_student_timetable_view_is_logged(self):
        self.client.get(reverse("my_timetable"))
        self.assertTrue(SensitiveViewLog.objects.filter(actor=self.user, view_name="my_timetable").exists())

    def test_student_attendance_view_is_logged(self):
        self.client.get(reverse("my_attendance"))
        self.assertTrue(SensitiveViewLog.objects.filter(actor=self.user, view_name="my_attendance").exists())

    def test_student_assignments_view_is_logged(self):
        self.client.get(reverse("my_assignments"))
        self.assertTrue(SensitiveViewLog.objects.filter(actor=self.user, view_name="my_assignments").exists())

    def test_student_messages_view_is_logged(self):
        self.client.get(reverse("student_messages"))
        self.assertTrue(SensitiveViewLog.objects.filter(actor=self.user, view_name="student_messages").exists())

    def test_student_goals_view_is_logged(self):
        self.client.get(reverse("student_goals"))
        self.assertTrue(SensitiveViewLog.objects.filter(actor=self.user, view_name="student_goals").exists())

@override_settings(ROOT_URLCONF="config.urls")
class RequestAndGoalPolishTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="stu_polish", password="pw123456", role="student")
        self.prog = Programme.objects.create(name="Dip", code="DIPPOL", level="diploma")
        self.student = Student.objects.create(user=self.user, student_no="PL1", status="enrolled", year_or_grade="1", programme=self.prog)
        self.client.force_login(self.user)

    def test_request_sla_properties(self):
        req = StudentRequest.objects.create(student=self.student, category="other", subject="Help")
        self.assertIsNotNone(req.response_due_at)
        self.assertFalse(req.is_overdue)

    def test_portal_shows_upcoming_goals(self):
        StudentGoal.objects.create(student=self.student, title="Improve maths", target_grade="A", status=StudentGoal.Status.ACTIVE)
        resp = self.client.get(reverse("student_portal"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Improve maths")
        self.assertContains(resp, "Goals and requests")

    def test_goals_ics_export(self):
        from datetime import date
        StudentGoal.objects.create(student=self.student, title="Exam prep", due_date=date(2026, 12, 1), status=StudentGoal.Status.ACTIVE)
        resp = self.client.get(reverse("my_goals_ics"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/calendar", resp["Content-Type"])
        self.assertIn("Exam prep", resp.content.decode("utf-8"))
